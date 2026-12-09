#!/bin/busybox sh
# Disposable QEMU guest init. No network, host mounts or real credentials.
set -eu
export PATH=/bin:/sbin
/bin/busybox --install -s /bin
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev
while IFS= read -r module; do
    [ -z "$module" ] || insmod "/modules/$module"
done < /modules/order
i=0
while [ ! -b /dev/vda ]; do
    i=$((i+1)); [ "$i" -lt 20 ]; sleep 1
done
# The sole virtual data disk may be mapped through a guest-only error target.
device=/dev/vda
case " $(cat /proc/cmdline) " in
  *" vl.phase=eio "*)
    [ "$(cat /sys/block/vda/size)" = 524288 ]
    mkdir -p /dev/mapper /run
    dmsetup --noudevsync --noudevrules create vl-data --table "0 524288 linear /dev/vda 0"
    dmsetup mknodes vl-data
    device=/dev/mapper/vl-data
    [ -b "$device" ]
    ;;
esac
mount -t ext4 -o rw "$device" /work
# Guest-only installation owned by an ordinary user.
chown 1000:1000 /work
chmod 700 /work
export VL_VM_ROOT=/work VL_VM_LAB=1
phase=invalid
VL_VM_JOURNAL=invalid
VL_VM_BOUNDARY=invalid
VL_VM_PROFILE=synthetic
VL_VM_RESOURCE=low
VL_VM_KEEPER=off
VL_VM_SOAK=short
VL_VM_LOAD=paced
for arg in $(cat /proc/cmdline); do
    case "$arg" in
      vl.phase=seed) phase=seed;;
      vl.phase=recover) phase=recover;;
      vl.phase=enospc) phase=enospc;;
      vl.phase=eio) phase=eio;;
      vl.phase=corruption) phase=corruption;;
      vl.phase=benchmark) phase=benchmark;;
      vl.phase=paired) phase=paired;;
      vl.phase=contention) phase=contention;;
      vl.phase=batch_contract) phase=batch_contract;;
      vl.phase=batch_load) phase=batch_load;;
      vl.load=paced) VL_VM_LOAD=paced;;
      vl.load=burst) VL_VM_LOAD=burst;;
      vl.load=overload) VL_VM_LOAD=overload;;
      vl.load=mixed) VL_VM_LOAD=mixed;;
      vl.keeper=on) VL_VM_KEEPER=on;;
      vl.soak=long) VL_VM_SOAK=long;;
      vl.phase=endurance) phase=endurance;;
      vl.phase=keeper_seed) phase=keeper_seed;;
      vl.phase=keeper_recover) phase=keeper_recover;;
      vl.resource=stress) VL_VM_RESOURCE=stress;;
      vl.resource=low) VL_VM_RESOURCE=low;;
      vl.resource=standard) VL_VM_RESOURCE=standard;;
      vl.journal=wal) VL_VM_JOURNAL=wal;;
      vl.journal=delete) VL_VM_JOURNAL=delete;;
      vl.boundary=before) VL_VM_BOUNDARY=before;;
      vl.boundary=after) VL_VM_BOUNDARY=after;;
      vl.profile=A) VL_VM_PROFILE=A;;
      vl.profile=S) VL_VM_PROFILE=S;;
      vl.profile=T) VL_VM_PROFILE=T;;
      vl.profile=synthetic) VL_VM_PROFILE=synthetic;;
    esac
done
export VL_VM_JOURNAL VL_VM_BOUNDARY VL_VM_PROFILE VL_VM_RESOURCE VL_VM_KEEPER VL_VM_SOAK
[ "$phase" != invalid ] && [ "$VL_VM_JOURNAL" != invalid ] && [ "$VL_VM_BOUNDARY" != invalid ]
case "$VL_VM_RESOURCE" in
  stress) cpu=1; min=1600000; max=2097152;;
  low) cpu=2; min=3500000; max=4194304;;
  standard) cpu=4; min=7500000; max=8388608;;
esac
[ "$(grep -c '^processor' /proc/cpuinfo)" -eq "$cpu" ]
mem=$(awk '/^MemTotal:/ {print $2}' /proc/meminfo)
[ "$mem" -ge "$min" ] && [ "$mem" -le "$max" ]
echo "VL_VM_RESOURCES $VL_VM_RESOURCE $cpu $mem"
echo "VL_VM_PROFILE phase=$phase journal=$VL_VM_JOURNAL boundary=$VL_VM_BOUNDARY profile=$VL_VM_PROFILE expected_uid=1000"
grep MemTotal /proc/meminfo
grep -c '^processor' /proc/cpuinfo
uname -a
if [ "$phase" = eio ]; then
    (
        i=0
        while [ ! -f /tmp/vl-eio-request ]; do
            i=$((i+1)); [ "$i" -lt 30 ]; sleep 1
        done
        echo VL_VM_DM_REQUEST_OBSERVED
        dmsetup --noudevsync --noudevrules suspend --noflush --nolockfs vl-data
        echo VL_VM_DM_SUSPENDED
        dmsetup --noudevsync --noudevrules reload vl-data --table "0 524288 error"
        echo VL_VM_DM_TABLE_LOADED
        dmsetup --noudevsync --noudevrules resume vl-data
        echo VL_VM_DM_RESUMED
        dmsetup table vl-data
        dmsetup table vl-data | awk 'NF==3 && $1==0 && $2==524288 && $3=="error" {ok=1} END{exit !ok}'
        echo VL_VM_DM_ERROR_ACTIVE
        printf 1 > /tmp/vl-eio-armed.tmp
        chmod 644 /tmp/vl-eio-armed.tmp
        mv /tmp/vl-eio-armed.tmp /tmp/vl-eio-armed
        i=0
        while [ ! -f /tmp/vl-eio-observed ]; do
            i=$((i+1)); [ "$i" -lt 30 ]; sleep 1
        done
        dmesg | tail -40
        dmesg | grep -Ei 'I/O error.*dm-0|Buffer I/O error on dev dm-0|EXT4-fs.*dm-0.*(error|aborted|read-only)'
        echo VL_VM_EIO_BOUNDARY_READY
    ) &
fi
# Paired experiment: fresh process and independent DB for each run. Alternate order.
if [ "$phase" = paired ]; then
    [ "$VL_VM_PROFILE" != synthetic ] && [ "$VL_VM_JOURNAL" = wal ]
    for repeat in 1 2 3; do
        variants="fresh keeper"
        if [ "$repeat" -eq 2 ]; then variants="keeper fresh"; fi
        for variant in $variants; do
            if ! su vl -s /bin/sh -c "export VL_VM_ROOT=/work VL_VM_LAB=1 VL_VM_JOURNAL=$VL_VM_JOURNAL VL_VM_BOUNDARY=$VL_VM_BOUNDARY VL_VM_PROFILE=$VL_VM_PROFILE VL_VM_RESOURCE=$VL_VM_RESOURCE VL_VM_REPEAT=$repeat VL_VM_VARIANT=$variant; /bin/vl-tests --exact vm_lab::db06_lab::benchmark --ignored --nocapture"; then
                echo VL_VM_GUEST_FAIL
                poweroff -f
            fi
        done
    done
    sync
    umount /work
    echo VL_VM_GUEST_PASS
    poweroff -f
fi
# Fresh process and DB per repetition; keep earlier wave behavior unchanged.
if [ "$phase" = benchmark ]; then
    [ "$VL_VM_PROFILE" != synthetic ]
    for repeat in 1 2 3; do
        if ! su vl -s /bin/sh -c "export VL_VM_ROOT=/work VL_VM_LAB=1 VL_VM_JOURNAL=$VL_VM_JOURNAL VL_VM_BOUNDARY=$VL_VM_BOUNDARY VL_VM_PROFILE=$VL_VM_PROFILE VL_VM_RESOURCE=$VL_VM_RESOURCE VL_VM_REPEAT=$repeat; /bin/vl-tests --exact vm_lab::db06_lab::benchmark --ignored --nocapture"; then
            echo VL_VM_GUEST_FAIL
            poweroff -f
        fi
    done
    sync
    umount /work
    echo VL_VM_GUEST_PASS
    poweroff -f
fi
# Open-loop explicit group experiment; each repeat has fresh process and DBs.
if [ "$phase" = batch_load ]; then
    [ "$VL_VM_PROFILE" != synthetic ] && [ "$VL_VM_JOURNAL" = wal ]
    for repeat in 1 2 3; do
        variants="legacy"
        if [ "$VL_VM_KEEPER" = on ]; then
            variants="fresh keeper"
            # Alternate order within the same resource profile and pattern.
            if [ "$repeat" -eq 2 ]; then variants="keeper fresh"; fi
        fi
        for variant in $variants; do
            variant_env="unset VL_VM_VARIANT;"
            case "$variant" in
                fresh|keeper) variant_env="export VL_VM_VARIANT=$variant;";;
                legacy) :;;
                *) exit 1;;
            esac
            if ! su vl -s /bin/sh -c "$variant_env export VL_VM_ROOT=/work VL_VM_LAB=1 VL_VM_JOURNAL=$VL_VM_JOURNAL VL_VM_BOUNDARY=$VL_VM_BOUNDARY VL_VM_PROFILE=$VL_VM_PROFILE VL_VM_RESOURCE=$VL_VM_RESOURCE VL_VM_REPEAT=$repeat VL_VM_LOAD=$VL_VM_LOAD; /bin/vl-tests --exact vm_lab::db06_lab::batch_load --ignored --nocapture"; then
                echo VL_VM_GUEST_FAIL
                poweroff -f
            fi
        done
    done
    sync
    umount /work
    echo VL_VM_GUEST_PASS
    poweroff -f
fi
# The selected tests and profile are fixed enumerations, not free-form commands.
testname="vm_lab::$phase"
if [ "$VL_VM_PROFILE" != synthetic ]; then
    [ "$phase" != seed ]
    testname="vm_lab::db06_lab::$phase"
fi
# su starts a non-root workload; variables supplied explicitly in fixed command.
if su vl -s /bin/sh -c "export VL_VM_ROOT=/work VL_VM_LAB=1 VL_VM_JOURNAL=$VL_VM_JOURNAL VL_VM_BOUNDARY=$VL_VM_BOUNDARY VL_VM_PROFILE=$VL_VM_PROFILE VL_VM_RESOURCE=$VL_VM_RESOURCE VL_VM_KEEPER=$VL_VM_KEEPER VL_VM_SOAK=$VL_VM_SOAK; /bin/vl-tests --exact $testname --ignored --nocapture"; then
    [ "$phase" = recover ] || [ "$phase" = enospc ] || [ "$phase" = corruption ] || [ "$phase" = contention ] || [ "$phase" = endurance ] || [ "$phase" = keeper_recover ] || [ "$phase" = batch_contract ]
    sync
    umount /work
    echo VL_VM_GUEST_PASS
    poweroff -f
else
    echo VL_VM_GUEST_FAIL
    poweroff -f
fi
