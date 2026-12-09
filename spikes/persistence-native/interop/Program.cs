using System;
using System.Runtime.InteropServices;
class Program {
    [DllImport("vl_persistence_probe", CallingConvention=CallingConvention.Cdecl, ExactSpelling=true)]
    static extern uint vl_probe_abi_version();
    [DllImport("vl_persistence_probe", CallingConvention=CallingConvention.Cdecl, ExactSpelling=true)]
    static extern int vl_probe_roundtrip(long value);
    static int Main() {
        if (vl_probe_abi_version() != 1) return 1;
        foreach (long value in new long[]{long.MinValue, -9007199254740993L, 0, 9007199254740993L, long.MaxValue})
            if (vl_probe_roundtrip(value) != 0) return 2;
        Console.WriteLine("C# P/Invoke 5/5 PASS");
        return 0;
    }
}
