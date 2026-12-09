#!/usr/bin/env python3
"""Build a minimal guest from signed Ubuntu apt packages and run an isolated QEMU lab.
Run only on a disposable Linux CI runner. No host files mounted in the guest.
"""
import argparse
import json
import os
import pathlib
import re
import shutil
import signal
import subprocess as sp
import tempfile
import time
from transaction_phases import transaction_phases
from batch_load_evidence import PATTERNS, summarize

P = pathlib.Path
RESOURCES={'stress':(2048,1,10*1024*1024,75),'low':(4096,2,30*1024*1024,150),'standard':(8192,4,150*1024*1024,1000)}
def run(*args, **kw):
    return sp.run(args, check=True, **kw)

def output(*args):
    return sp.check_output(args, text=True)

def build_guest(work, binary, kernel, with_dm=False, with_profiles=False):
    root = work / "root"
    for name in ("bin","sbin","etc","proc","sys","dev","work","modules","tmp"):
        (root/name).mkdir(parents=True, exist_ok=True)
    (root/"tmp").chmod(0o1777)
    shutil.copy2("/bin/busybox", root/"bin/busybox")
    (root/"bin/sh").symlink_to("busybox")
    shutil.copy2(binary, root/"bin/vl-tests")
    shutil.copy2(P(__file__).with_name("guest-init.sh"), root/"init")
    (root/"init").chmod(0o755)
    (root/"etc/passwd").write_text("root:x:0:0:root:/root:/bin/sh\nvl:x:1000:1000:lab:/work:/bin/sh\n")
    (root/"etc/group").write_text("root:x:0:\nvl:x:1000:\n")
    if with_profiles:
        fixture_root=P(os.environ["VL_DB06_FIXTURES"]).resolve(strict=True)
        for profile in ("A","S","T"):
            for journal in ("wal","delete"):
                case=f"{profile}-{journal}"
                dest=root/"db06"/case
                dest.mkdir(parents=True,mode=0o755)
                for name in ("candidate.sqlite","reference.sqlite"):
                    source=fixture_root/case/name
                    assert source.is_file() and not source.is_symlink()
                    for suffix in ("-wal","-shm","-journal"):
                        assert not (source.parent/(name+suffix)).exists(),f"fixture sidecar {case}/{name}{suffix}"
                    shutil.copyfile(source,dest/name)
                    (dest/name).chmod(0o444)
                    run("sha256sum",str(dest/name))
    # Preserve the loader and dependency path expected by the native binary.
    binaries=[binary]
    if with_dm:
        dm=P(shutil.which("dmsetup") or "/usr/sbin/dmsetup").resolve(strict=True)
        shutil.copy2(dm,root/"bin/dmsetup")
        binaries.append(dm)
    for line in "\n".join(output("ldd",str(b)) for b in binaries).splitlines():
        if "not found" in line:
            raise RuntimeError(line)
        match = re.search(r"(/[^\s]+)\s+\(",line)
        if match:
            source = P(match.group(1))
            dest = root/str(source).lstrip("/")
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(source,dest)
            dest.chmod(0o755)
    version = kernel.name.removeprefix("vmlinuz-")
    modules = []
    for name in ("virtio_pci","virtio_blk","ext4") + (("dm_mod",) if with_dm else ()) :
        for line in output("modprobe","-S",version,"--show-depends",name).splitlines():
            if line.startswith("builtin "):
                continue
            if not line.startswith("insmod "):
                raise RuntimeError(f"unrecognized module directive {line}")
            source = P(line.split()[1])
            name = source.name.split(".ko")[0]+".ko"
            if name in modules:
                continue
            dest = root/"modules"/name
            if source.suffix in (".zst",".xz",".gz"):
                cmd = {".zst":"zstd",".xz":"xz",".gz":"gzip"}[source.suffix]
                with dest.open("wb") as out:
                    run(cmd,"-dc",str(source),stdout=out)
            else:
                shutil.copyfile(source,dest)
            modules.append(name)
    (root/"modules/order").write_text("\n".join(modules)+"\n")
    archive = work/"initramfs.cpio"
    with archive.open("wb") as out:
        names = b"\0".join(os.fsencode(str(x.relative_to(root))) for x in sorted(root.rglob("*")))+b"\0"
        run("cpio","--null","-o","-H","newc","--quiet","--owner=0:0",cwd=root,input=names,stdout=out)
    compressed=work/"initramfs.cpio.gz"
    with compressed.open("wb") as out:
        run("gzip","-n","-c",str(archive),stdout=out)
    return compressed

def boot(work,kernel,initramfs,disk,journal,phase,boundary,profile='synthetic',resource='low',keeper=False,soak=False,load_pattern='paced'):
    ram,cpu,bps,iops=RESOURCES[resource]
    log=work/f"{resource}-{profile}-{journal}-{boundary}-{phase}-{load_pattern}.log"
    cmd=["qemu-system-x86_64","-machine","q35","-accel","tcg,thread=multi",
         "-cpu","qemu64","-smp",str(cpu),"-m",str(ram),"-display","none","-monitor","none",
         "-serial","stdio","-nic","none","-no-reboot","-kernel",str(kernel),"-initrd",str(initramfs),
         "-append",f"console=ttyS0 rdinit=/init panic=1 quiet vl.phase={phase} vl.journal={journal} vl.boundary={boundary} vl.profile={profile} vl.resource={resource} vl.keeper={'on' if keeper else 'off'} vl.soak={'long' if soak else 'short'} vl.load={load_pattern}",
         "-drive",f"file={disk},format=raw,if=virtio,cache=none,aio=threads,bps={bps},iops={iops}"]
    # Only for the light Standard paired workload: expose the same guest
    # address-space size without promising 8 GiB of physical host RAM.
    # Do not change host overcommit settings, use swap, or downscale the guest.
    sparse=(resource=="standard" and phase in ("paired","endurance"))
    def kib_field(path,name):
        return int(next(line.split()[1] for line in P(path).read_text().splitlines() if line.startswith(name+":")))
    if sparse:
        host_available=kib_field("/proc/meminfo","MemAvailable")
        mode=P("/proc/sys/vm/overcommit_memory").read_text().strip()
        print("VL_HOST_MEMORY_PREFLIGHT",json.dumps({"available_kib":host_available,"overcommit_mode":mode,
              "qemu_rss_limit_kib":2097152}),flush=True)
        if host_available<3*1024*1024 or mode=="2":
            raise RuntimeError("host does not support bounded light sparse-memory experiment")
        cmd[cmd.index("q35")]="q35,memory-backend=vlmem"
        cmd.extend(["-object",f"memory-backend-ram,id=vlmem,size={ram}M,reserve=off,prealloc=off"])
    print("QEMU_PROFILE",json.dumps({"journal":journal,"phase":phase,"boundary":boundary,"profile":profile,"resource":resource,"ram_mib":ram,
          "vcpus":cpu,"accel":"tcg","max_bps":bps,"max_iops":iops,"sparse_host_memory":sparse}),flush=True)
    with log.open("wb") as stream:
        process=sp.Popen(cmd,stdout=stream,stderr=sp.STDOUT)
        try:
            deadline=time.monotonic()+120
            if phase in ("seed","eio","keeper_seed"):
                marker=b"VL_VM_BOUNDARY_READY" if phase in ("seed","keeper_seed") else b"VL_VM_EIO_BOUNDARY_READY"
                while time.monotonic()<deadline:
                    if marker in log.read_bytes().splitlines():
                        process.kill()
                        assert process.wait(timeout=10)==-signal.SIGKILL
                        print("HOST_SIGKILL_CONFIRMED",journal,boundary,phase,profile,flush=True)
                        return
                    if process.poll() is not None:
                        raise RuntimeError("guest exited before commit boundary")
                    time.sleep(.15)
                raise TimeoutError("guest boundary not observed")
            if sparse:
                peak=0
                deadline=time.monotonic()+180
                while process.poll() is None:
                    if time.monotonic()>=deadline:
                        raise TimeoutError("bounded Standard comparison timed out")
                    try:
                        rss=kib_field(f"/proc/{process.pid}/status","VmRSS")
                    except (FileNotFoundError,StopIteration):
                        if process.poll() is not None: break
                        time.sleep(.05);continue
                    peak=max(peak,rss)
                    if rss>2097152 or kib_field("/proc/meminfo","MemAvailable")<1024*1024:
                        raise RuntimeError("host headroom guard refused lightweight Standard guest")
                    time.sleep(.1)
                print("VL_HOST_MEMORY_OBSERVED",json.dumps({"profile":profile,"sampled_peak_rss_kib":peak}),flush=True)
                rc=process.wait(timeout=5)
            else:
                rc=process.wait(timeout=420 if soak else 180 if phase in ("benchmark","contention","paired","endurance","keeper_recover","batch_contract","batch_load") else 120)
            data=log.read_bytes()
            if rc or b"VL_VM_GUEST_PASS" not in data.splitlines() or b"VL_VM_RECOVERY_OK" not in data.splitlines():
                raise RuntimeError(f"guest recovery failed rc={rc}")
            print("VM_RECOVERY_PASS",journal,boundary,profile,phase,flush=True)
            if phase in ("benchmark","contention","paired","endurance","keeper_recover","batch_contract","batch_load"):
                return data.decode(errors="strict").splitlines()
        finally:
            if process.poll() is None:
                process.kill();process.wait(timeout=10)
            print(log.read_text(errors="replace")[-20000:],flush=True)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--wave', choices=('01','02','03'),default='01')
    parser.add_argument('--profiles',action='store_true')
    parser.add_argument('--resource',choices=tuple(RESOURCES))
    parser.add_argument('--contention',action='store_true')
    parser.add_argument('--paired',action='store_true')
    parser.add_argument('--batch-contract',action='store_true')
    parser.add_argument('--batch-load',choices=PATTERNS)
    parser.add_argument('--paired-load',action='store_true',help='pair fresh and idle WAL keeper under identical batch-load schedules')
    parser.add_argument('--endurance',action='store_true')
    parser.add_argument('--keeper-faults',action='store_true')
    parser.add_argument('--soak',action='store_true')
    args=parser.parse_args()
    if args.profiles and args.wave not in ('02','03'): parser.error('--profiles requires wave 02 or 03')
    if args.wave=='03' and (not args.profiles or not args.resource): parser.error('wave 03 requires --profiles and --resource')
    if args.batch_contract and (args.wave!='03' or args.resource!='low' or any((args.contention,args.paired,args.endurance,args.keeper_faults,args.soak,args.batch_load))):
        parser.error('--batch-contract requires exclusive wave 03 Low-End profile mode')
    if args.batch_load and (args.wave!='03' or args.resource!='low' or any((args.contention,args.paired,args.endurance,args.keeper_faults,args.soak,args.batch_contract))):
        parser.error('--batch-load requires exclusive wave 03 Low-End profile mode')
    if args.paired_load and not args.batch_load: parser.error('--paired-load requires --batch-load')
    binary=P(os.environ["VL_LAB_BINARY"]).resolve(strict=True)
    kernel=P(os.environ["VL_LAB_KERNEL"]).resolve(strict=True)
    # Copy kernel with its original version name (provided by CI) outside /boot.
    assert kernel.name.startswith("vmlinuz-")
    with tempfile.TemporaryDirectory(prefix="vl-qemu-",dir=os.environ["RUNNER_TEMP"]) as temp:
        work=P(temp)
        initramfs=build_guest(work,binary,kernel,with_dm=args.wave=="02" or args.keeper_faults,with_profiles=args.profiles)
        run("sha256sum",str(kernel),str(initramfs),str(binary))
        run("qemu-system-x86_64","--version")
        if args.batch_load:
            count=0
            for profile in ("A","S","T"):
                disk=work/f"{profile}-{args.batch_load}-batch-load.raw"
                with disk.open("xb") as file:
                    file.truncate(256*1024*1024)
                run("mkfs.ext4","-q","-F","-m","0",str(disk))
                lines=boot(work,kernel,initramfs,disk,"wal","batch_load","before",profile,args.resource,keeper=args.paired_load,load_pattern=args.batch_load)
                expected={(profile,args.batch_load,str(r),str(s)) for r in (1,2,3) for s in (1,4,8)}
                if args.paired_load:
                    expected={(*key,v) for key in expected for v in ("fresh","keeper")}
                width=5 if args.paired_load else 4
                markers=[tuple(x.split()[1:]) for x in lines if x.startswith("VL_BATCH_LOAD_PASS ")]
                if len(markers)!=len(expected) or set(markers)!=expected:
                    raise ValueError("incomplete or duplicate batch load cases")
                trace=[x.split()[1:] for x in lines if x.startswith("VL_BATCH_LOAD_ROW ")]
                if len(trace)!=96*len(expected) or any(tuple(row[:width]) not in expected for row in trace):
                    raise ValueError("unexpected batch load trace")
                for key in sorted(expected):
                    rows=[row[width:] for row in trace if tuple(row[:width])==key]
                    record=summarize(rows,int(key[3]),args.batch_load)
                    if args.paired_load: record["variant"]=key[4]
                    print("VL_BATCH_LOAD_RECORD",json.dumps(dict(resource=args.resource,profile=profile,pattern=args.batch_load,repeat=int(key[2]),size=int(key[3]),**record),separators=(",",":")),flush=True)
                    count+=1
                disk.unlink()
            expected_count=54 if args.paired_load else 27
            if count!=expected_count: raise ValueError("incomplete batch load matrix")
            marker="VL_WAVE03_PAIRED_LOAD_PASS" if args.paired_load else "VL_WAVE03_BATCH_LOAD_PASS"
            print(marker,args.batch_load,f"{count}/{expected_count}",flush=True)
            return
        if args.batch_contract:
            count=0
            for profile in ("A","S","T"):
                disk=work/f"{profile}-batch-contract.raw"
                with disk.open("xb") as file:
                    file.truncate(256*1024*1024)
                run("mkfs.ext4","-q","-F","-m","0",str(disk))
                lines=boot(work,kernel,initramfs,disk,"wal","batch_contract","before",profile,args.resource)
                markers=[x for x in lines if x.startswith("VL_BATCH_CONTRACT_PASS ")]
                assert markers==[f"VL_BATCH_CONTRACT_PASS {profile} {size}" for size in (1,4,8)],markers
                count+=len(markers);disk.unlink()
            assert count==9
            print("VL_WAVE03_BATCH_CONTRACT_PASS 9/9",flush=True)
            return
        if args.wave=="03" and args.keeper_faults:
            assert args.resource=="low"
            count=0
            for profile in ("A","S","T"):
                for phase,size in (("enospc",32),("eio",256)):
                    disk=work/f"{profile}-{phase}-keeper.raw"
                    with disk.open("xb") as file:
                        file.truncate(size*1024*1024)
                    run("mkfs.ext4","-q","-F","-m","0",str(disk))
                    boot(work,kernel,initramfs,disk,"wal",phase,"before",profile,args.resource,keeper=True)
                    if phase=="eio":
                        boot(work,kernel,initramfs,disk,"wal","recover","before",profile,args.resource)
                    disk.unlink();count+=1
                    print("VL_KEEPER_FAULT_PASS",profile,phase,flush=True)
            assert count==6
            print("VL_WAVE03_KEEPER_FAULT_PASS 6/6",flush=True)
            return
        if args.wave=="03" and args.endurance:
            count=0
            assert not args.soak or args.resource=="low"
            profiles=("T",) if args.soak else ("A","S","T")
            epochs_expected=40 if args.soak else 8
            writes_expected=epochs_expected*32
            for profile in profiles:
                disk=work/f"{args.resource}-{profile}-endurance.raw"
                with disk.open("xb") as file:
                    file.truncate(256*1024*1024)
                run("mkfs.ext4","-q","-F","-m","0",str(disk))
                lines=boot(work,kernel,initramfs,disk,"wal","endurance","before",profile,args.resource,soak=args.soak)
                lines=[line.removeprefix("test vm_lab::db06_lab::endurance ... ") for line in lines]
                key=[args.resource,profile]
                def rows(prefix):
                    return [x.split()[3:] for x in lines if x.split()[:3]==[prefix]+key]
                samples=rows("VL_ENDURANCE_SAMPLE")
                epochs=rows("VL_ENDURANCE_EPOCH")
                passes=rows("VL_ENDURANCE_PASS")
                assert [int(x[0]) for x in samples]==list(range(1,writes_expected+1))
                assert [int(x[0]) for x in epochs]==list(range(1,epochs_expected+1))
                assert len(passes)==1
                n,elapsed,peak_wal,peak_rss=map(int,passes[0])
                assert n==writes_expected and elapsed>=epochs_expected*8000 and peak_wal<16*1024*1024 and peak_rss<32768
                epoch_rows=[list(map(int,x)) for x in epochs]
                assert all(log>copied>=0 and all_frames==done>0 for _,log,copied,all_frames,done,_,_ in epoch_rows)
                raw=[int(x[1]) for x in samples]
                assert all(x>0 for x in raw)
                print("VL_ENDURANCE_RECORD",json.dumps({"resource":args.resource,"profile":profile,
                    "elapsed_ms":elapsed,"samples_us":raw,"epochs":epoch_rows,"peak_wal_bytes":peak_wal,"peak_rss_kib":peak_rss},separators=(",",":")),flush=True)
                disk.unlink();count+=1
            assert count==len(profiles)
            if args.soak:
                print("VL_WAVE03_SOAK_PASS",args.resource,"1/1",flush=True)
                return
            print("VL_WAVE03_ENDURANCE_PASS",args.resource,"3/3",flush=True)
            # School low-end is the declared target; run whole-VM interruption
            # tests here, separately from the clean-shutdown endurance disks.
            if args.resource=="low":
                cases=0
                for profile in ("A","S","T"):
                    for boundary in ("before","after"):
                        disk=work/f"{profile}-{boundary}-keeper.raw"
                        with disk.open("xb") as file:
                            file.truncate(256*1024*1024)
                        run("mkfs.ext4","-q","-F","-m","0",str(disk))
                        boot(work,kernel,initramfs,disk,"wal","keeper_seed",boundary,profile,args.resource)
                        lines=boot(work,kernel,initramfs,disk,"wal","keeper_recover",boundary,profile,args.resource)
                        assert lines.count(f"VL_KEEPER_CRASH_PASS {profile} {boundary}")==1
                        disk.unlink();cases+=1
                assert cases==6
                print("VL_WAVE03_KEEPER_CRASH_PASS 6/6",flush=True)
            return
        if args.wave=="03" and args.paired:
            count=0
            for profile in ("A","S","T"):
                disk=work/f"{args.resource}-{profile}-paired.raw"
                with disk.open("xb") as file:
                    file.truncate(256*1024*1024)
                run("mkfs.ext4","-q","-F","-m","0",str(disk))
                lines=boot(work,kernel,initramfs,disk,"wal","paired","before",profile,args.resource)
                expected={(f"{args.resource}-{v}",profile,"wal",str(i)) for v in ("fresh","keeper") for i in (1,2,3)}
                observed=[tuple(x.split()[1:]) for x in lines if x.startswith("VL_BENCH_CASE_PASS ")]
                assert len(observed)==6 and set(observed)==expected,observed
                for repeat in (1,2,3):
                    for variant in ("fresh","keeper"):
                        key=[f"{args.resource}-{variant}",profile,"wal",str(repeat)]
                        def rows(prefix):
                            return [x.split()[5:] for x in lines if x.split()[:5]==[prefix]+key]
                        samples=rows("VL_BENCH_SAMPLE")
                        workers=rows("VL_BENCH_WORKER")
                        phases=rows("VL_BENCH_PHASE")
                        tx_phases=transaction_phases(rows("VL_BENCH_TX"),phases)
                        for data in (samples,workers,phases):
                            assert [int(x[0]) for x in data]==list(range(1,29)),(key,data)
                        for singleton in ("VL_BENCH_MEMORY","VL_BENCH_STARTUP","VL_BENCH_FINAL"):
                            assert len(rows(singleton))==1,(key,singleton)
                        raw=[int(x[1]) for x in samples]
                        assert all(x>0 for x in raw)
                        mem=list(map(int,rows("VL_BENCH_MEMORY")[0]))
                        final=list(map(int,rows("VL_BENCH_FINAL")[0]))
                        record={"resource":args.resource,"profile":profile,"variant":variant,"repeat":repeat,
                            "startup_us":int(rows("VL_BENCH_STARTUP")[0][0]),"shutdown_us":final[0],"wal_bytes_before_close":final[1],
                            "warmup_us":raw[:4],"samples_us":raw[4:],"queue_service_us":[list(map(int,x[1:])) for x in workers[4:]],
                            "admission_operation_finish_us":[list(map(int,x[1:])) for x in phases[4:]],
                            "begin_sql_commit_us":tx_phases[4:],"warmup_begin_sql_commit_us":tx_phases[:4],
                            "peak_rss_kib":mem[0],"end_pss_kib":mem[1],"sqlite_heap_peak_bytes":mem[2]}
                        print("VL_PAIRED_RECORD",json.dumps(record,separators=(",",":")),flush=True)
                        count+=1
                disk.unlink()
            assert count==18
            print("VL_WAVE03_PAIRED_PASS",args.resource,"18/18",flush=True)
            return
        if args.wave=="03" and args.contention:
            count=0
            for profile in ("A","S","T"):
                for journal in ("wal","delete"):
                    disk=work/f"{args.resource}-{profile}-{journal}-contention.raw"
                    with disk.open("xb") as file:
                        file.truncate(256*1024*1024)
                    run("mkfs.ext4","-q","-F","-m","0",str(disk))
                    lines=boot(work,kernel,initramfs,disk,journal,"contention","before",profile,args.resource)
                    key=[args.resource,profile,journal]
                    marker=["VL_CONTENTION_PASS",*key,"16","32"]
                    assert sum(line.split()==marker for line in lines)==1
                    lines=[line.removeprefix("test vm_lab::db06_lab::contention ... ") for line in lines]
                    samples=[line.split()[4:] for line in lines if line.split()[:4]==["VL_CONTENTION_SAMPLE",*key]]
                    assert [int(x[0]) for x in samples]==list(range(1,33))
                    raw=[int(x[1]) for x in samples]
                    assert all(x>0 for x in raw)
                    print("VL_CONTENTION_RECORD",json.dumps({"resource":args.resource,"profile":profile,"journal":journal,"rounds":16,
                        "accepted":50,"refused":16,"samples_us":raw,"p95_us":sorted(raw)[30],"max_us":max(raw)},separators=(",",":")),flush=True)
                    disk.unlink();count+=1
            assert count==6
            print("VL_WAVE03_CONTENTION_PASS",args.resource,"6/6",flush=True)
            return
        if args.wave=="03":
            records=[]
            for profile in ("A","S","T"):
                for journal in ("wal","delete"):
                    disk=work/f"{args.resource}-{profile}-{journal}.raw"
                    with disk.open("xb") as file:
                        file.truncate(256*1024*1024)
                    run("mkfs.ext4","-q","-F","-m","0",str(disk))
                    lines=boot(work,kernel,initramfs,disk,journal,"benchmark","before",profile,args.resource)
                    cases=[line.split() for line in lines if line.startswith("VL_BENCH_CASE_PASS ")]
                    assert cases==[["VL_BENCH_CASE_PASS",args.resource,profile,journal,str(i)] for i in (1,2,3)],cases
                    for repeat in (1,2,3):
                        key=[args.resource,profile,journal,str(repeat)]
                        def rows(prefix):
                            normalized=[line.removeprefix("test vm_lab::db06_lab::benchmark ... ") for line in lines]
                            return [line.split()[5:] for line in normalized if line.split()[:5]==[prefix]+key]
                        samples=rows("VL_BENCH_SAMPLE")
                        workers=rows("VL_BENCH_WORKER")
                        phases=rows("VL_BENCH_PHASE")
                        tx_phases=transaction_phases(rows("VL_BENCH_TX"),phases)
                        assert [int(x[0]) for x in samples]==list(range(1,29))
                        assert [int(x[0]) for x in workers]==list(range(1,29))
                        assert len(rows("VL_BENCH_MEMORY"))==len(rows("VL_BENCH_STARTUP"))==1
                        raw=[int(x[1]) for x in samples]
                        assert all(x>0 for x in raw)
                        ordered=sorted(raw[4:])
                        # Nearest rank empirical percentiles, not confidence intervals.
                        rank=lambda p:ordered[(len(ordered)*p+99)//100-1]
                        mem=list(map(int,rows("VL_BENCH_MEMORY")[0]))
                        record={"resource":args.resource,"profile":profile,"journal":journal,"repeat":repeat,
                            "startup_us":int(rows("VL_BENCH_STARTUP")[0][0]),
                            "warmup_us":raw[:4],"samples_us":raw[4:],"worker_queue_service_us":[list(map(int,x[1:])) for x in workers[4:]],
                            "admission_operation_finish_us":[list(map(int,x[1:])) for x in phases[4:]],
                            "begin_sql_commit_us":tx_phases[4:],"warmup_begin_sql_commit_us":tx_phases[:4],
                            "p50_us":rank(50),"p95_us":rank(95),"max_us":max(ordered),
                            "peak_rss_kib":mem[0],"end_pss_kib":mem[1],"sqlite_heap_peak_bytes":mem[2]}
                        records.append(record)
                        print("VL_BENCH_RECORD",json.dumps(record,separators=(",",":")),flush=True)
                    disk.unlink()
            assert len(records)==18
            print("VL_WAVE03_PROFILE_PASS",args.resource,"18/18",flush=True)
            return
        if args.profiles:
            count=0
            for profile in ("A","S","T"):
                for journal in ("wal","delete"):
                    for phase,size in (("enospc",32),("eio",256),("corruption",256)):
                        disk=work/f"{profile}-{journal}-{phase}.raw"
                        with disk.open("xb") as file:
                            file.truncate(size*1024*1024)
                        run("mkfs.ext4","-q","-F","-m","0",str(disk))
                        boot(work,kernel,initramfs,disk,journal,phase,"before",profile)
                        if phase=="eio":
                            boot(work,kernel,initramfs,disk,journal,"recover","before",profile)
                        disk.unlink()
                        count+=1
                        print("VL_DB06_CASE_PASS",profile,journal,phase,flush=True)
            assert count==18
            print("VL_WAVE02_DB06_PASS 18/18",flush=True)
            return
        if args.wave=="02":
            for journal in ("wal","delete"):
                disk=work/f"{journal}-enospc.raw"
                with disk.open("xb") as file:
                    file.truncate(32*1024*1024)
                run("mkfs.ext4","-q","-F","-m","0",str(disk))
                boot(work,kernel,initramfs,disk,journal,"enospc","before")
                disk.unlink()
            print("VL_WAVE02_ENOSPC_PASS 2/2",flush=True)
            for journal in ("wal","delete"):
                disk=work/f"{journal}-eio.raw"
                with disk.open("xb") as file:
                    file.truncate(256*1024*1024)
                run("mkfs.ext4","-q","-F","-m","0",str(disk))
                boot(work,kernel,initramfs,disk,journal,"eio","before")
                boot(work,kernel,initramfs,disk,journal,"recover","before")
                disk.unlink()
            print("VL_WAVE02_EIO_PASS 2/2",flush=True)
            for journal in ("wal","delete"):
                disk=work/f"{journal}-corruption.raw"
                with disk.open("xb") as file:
                    file.truncate(256*1024*1024)
                run("mkfs.ext4","-q","-F","-m","0",str(disk))
                boot(work,kernel,initramfs,disk,journal,"corruption","before")
                disk.unlink()
            print("VL_WAVE02_CORRUPTION_PASS 4/4",flush=True)
            return
        for journal in ("wal","delete"):
            for boundary in ("before","after"):
                disk=work/f"{journal}-{boundary}.raw"
                with disk.open("xb") as file:
                    file.truncate(256*1024*1024)
                run("mkfs.ext4","-q","-F","-m","0",str(disk))
                boot(work,kernel,initramfs,disk,journal,"seed",boundary)
                boot(work,kernel,initramfs,disk,journal,"recover",boundary)
                disk.unlink()
        print("VL_VIRTUAL_LAB_PASS 4/4",flush=True)
if __name__=="__main__":
    main()
