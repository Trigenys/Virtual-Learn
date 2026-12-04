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
mount -t ext4 -o rw /dev/vda /work
# Guest-only installation owned by an ordinary user.
chown 1000:1000 /work
chmod 700 /work
export VL_VM_ROOT=/work VL_VM_LAB=1
phase=invalid
VL_VM_JOURNAL=invalid
VL_VM_BOUNDARY=invalid
for arg in $(cat /proc/cmdline); do
    case "$arg" in
      vl.phase=seed) phase=seed;;
      vl.phase=recover) phase=recover;;
      vl.phase=enospc) phase=enospc;;
      vl.journal=wal) VL_VM_JOURNAL=wal;;
      vl.journal=delete) VL_VM_JOURNAL=delete;;
      vl.boundary=before) VL_VM_BOUNDARY=before;;
      vl.boundary=after) VL_VM_BOUNDARY=after;;
    esac
done
export VL_VM_JOURNAL VL_VM_BOUNDARY
[ "$phase" != invalid ] && [ "$VL_VM_JOURNAL" != invalid ] && [ "$VL_VM_BOUNDARY" != invalid ]
[ "$(grep -c '^processor' /proc/cpuinfo)" -eq 2 ]
mem=$(awk '/^MemTotal:/ {print $2}' /proc/meminfo)
[ "$mem" -ge 3500000 ] && [ "$mem" -le 4194304 ]
echo "VL_VM_PROFILE phase=$phase journal=$VL_VM_JOURNAL boundary=$VL_VM_BOUNDARY expected_uid=1000"
grep MemTotal /proc/meminfo
grep -c '^processor' /proc/cpuinfo
uname -a
# su starts a non-root workload; variables supplied explicitly in fixed command.
if su vl -s /bin/sh -c "export VL_VM_ROOT=/work VL_VM_LAB=1 VL_VM_JOURNAL=$VL_VM_JOURNAL VL_VM_BOUNDARY=$VL_VM_BOUNDARY; /bin/vl-tests --exact vm_lab::$phase --ignored --nocapture"; then
    [ "$phase" = recover ] || [ "$phase" = enospc ]
    sync
    umount /work
    echo VL_VM_GUEST_PASS
    poweroff -f
else
    echo VL_VM_GUEST_FAIL
    poweroff -f
fi
