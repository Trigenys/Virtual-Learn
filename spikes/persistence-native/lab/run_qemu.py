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

P = pathlib.Path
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

def boot(work,kernel,initramfs,disk,journal,phase,boundary,profile='synthetic'):
    log=work/f"{profile}-{journal}-{boundary}-{phase}.log"
    cmd=["qemu-system-x86_64","-machine","q35","-accel","tcg,thread=multi",
         "-cpu","qemu64","-smp","2","-m","4096","-display","none","-monitor","none",
         "-serial","stdio","-nic","none","-no-reboot","-kernel",str(kernel),"-initrd",str(initramfs),
         "-append",f"console=ttyS0 rdinit=/init panic=1 quiet vl.phase={phase} vl.journal={journal} vl.boundary={boundary} vl.profile={profile}",
         "-drive",f"file={disk},format=raw,if=virtio,cache=none,aio=threads,bps=31457280,iops=150"]
    print("QEMU_PROFILE",json.dumps({"journal":journal,"phase":phase,"boundary":boundary,"profile":profile,"ram_mib":4096,
          "vcpus":2,"accel":"tcg","max_bps":31457280,"max_iops":150}),flush=True)
    with log.open("wb") as stream:
        process=sp.Popen(cmd,stdout=stream,stderr=sp.STDOUT)
        try:
            deadline=time.monotonic()+120
            if phase in ("seed","eio"):
                marker=b"VL_VM_BOUNDARY_READY" if phase=="seed" else b"VL_VM_EIO_BOUNDARY_READY"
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
            rc=process.wait(timeout=120)
            data=log.read_bytes()
            if rc or b"VL_VM_GUEST_PASS" not in data.splitlines() or b"VL_VM_RECOVERY_OK" not in data.splitlines():
                raise RuntimeError(f"guest recovery failed rc={rc}")
            print("VM_RECOVERY_PASS",journal,boundary,profile,phase,flush=True)
        finally:
            if process.poll() is None:
                process.kill();process.wait(timeout=10)
            print(log.read_text(errors="replace")[-20000:],flush=True)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--wave', choices=('01','02'),default='01')
    parser.add_argument('--profiles',action='store_true')
    args=parser.parse_args()
    if args.profiles and args.wave!='02': parser.error('--profiles requires wave 02')
    binary=P(os.environ["VL_LAB_BINARY"]).resolve(strict=True)
    kernel=P(os.environ["VL_LAB_KERNEL"]).resolve(strict=True)
    # Copy kernel with its original version name (provided by CI) outside /boot.
    assert kernel.name.startswith("vmlinuz-")
    with tempfile.TemporaryDirectory(prefix="vl-qemu-",dir=os.environ["RUNNER_TEMP"]) as temp:
        work=P(temp)
        initramfs=build_guest(work,binary,kernel,with_dm=args.wave=="02",with_profiles=args.profiles)
        run("sha256sum",str(kernel),str(initramfs),str(binary))
        run("qemu-system-x86_64","--version")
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
