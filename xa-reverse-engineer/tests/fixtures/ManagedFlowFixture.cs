#nullable enable
using System;
using System.Text;

public static class FlowFixture
{
    public static string Field = "";
    public static int ScanText(string first, string second) => first.Length + second.Length;
    static void Log(string text) { }
    static void NoOp() { }
    static void Mutate(ref string text) { text = "90 90 90 90 90"; }
    static void MutateBytes(byte[] value) { value[0] = 0; }
    static bool TryScanText(string text, out int result) { result = 0; return true; }
    public static int Direct() => ScanText("48 8B 05 AA BB CC DD", "90 90 90 90 90");
    public static int Decoy() { Log("AA BB CC DD EE"); return ScanText("48 8B 05 AA BB CC DD", "label"); }
    public static int Distant() { var s = "48 8B 05 AA BB CC DD"; NoOp(); NoOp(); NoOp(); NoOp(); NoOp(); NoOp(); NoOp(); NoOp(); NoOp(); NoOp(); NoOp(); NoOp(); NoOp(); NoOp(); NoOp(); NoOp(); NoOp(); NoOp(); return ScanText(s, "label"); }
    public static int Local(bool choice) { string text; if (choice) text = "48 8B 05 AA BB CC DD"; else text = "48 8B 05 AA BB CC DD"; return ScanText(text, "label"); }
    public static int Conflict(bool choice) { string text; if (choice) text = "48 8B 05 AA BB CC DD"; else text = "90 90 90 90 90"; return ScanText(text, "label"); }
    public static void Store() { var text = "48 8B 05 AA BB CC DD"; Field = text; }
    public static int Encoded() => ScanText(Encoding.UTF8.GetString(Convert.FromBase64String("NDggOEIgMDUgQUEgQkIgQ0MgREQ=")), "label");
    public static int Hex() => ScanText(Encoding.ASCII.GetString(Convert.FromHexString("3438203842203035204141204242204343204444")), "label");
    static string Decode(string text) => Encoding.UTF8.GetString(Convert.FromBase64String(text));
    public static int Wrapped() => ScanText(Decode("NDggOEIgMDUgQUEgQkIgQ0MgREQ="), "label");
    public static int Concatenated() { var left = "48 8B 05 "; var right = "AA BB CC DD"; return ScanText(string.Concat(left, right), "label"); }
    public static int Replaced() => ScanText("48-8B-05-AA-BB-CC-DD".Replace('-', ' '), "label");
    public static int ByRef() { var text = "48 8B 05 AA BB CC DD"; Mutate(ref text); return ScanText(text, "label"); }
    public static bool OutParameter() => TryScanText("48 8B 05 AA BB CC DD", out var result);
    public static int ArrayAlias() { var bytes = Convert.FromBase64String("NDggOEIgMDUgQUEgQkIgQ0MgREQ="); MutateBytes(bytes); return ScanText(Encoding.UTF8.GetString(bytes), "label"); }
    public static int ExceptionRegion() { try { return ScanText("48 8B 05 AA BB CC DD", "label"); } catch { return 0; } }
    static int Mix(int value) => (value ^ 106) + 3;
    public static int Arithmetic() => Mix(7);
    static int Ordered(int first, int second) => (first - second) * 100 + ((first << second) | (first >> second));
    public static int ArithmeticOrder() => Ordered(9, 2);
    static int OverflowHelper(int value) => unchecked((value + int.MaxValue) * 3);
    public static int Overflow() => OverflowHelper(5);
    static int ShiftHelper(int value, int count) => (value >> count) ^ (int)((uint)value >> count);
    public static int UnsignedShift() => ShiftHelper(-16, 2);
    static string Reassign(string value) { value = "48 8B 05 AA BB CC DD"; return value; }
    public static int ReassignedParameter() => ScanText(Reassign("AA BB CC DD EE"), "label");
    public static string ConditionalParameter(string value, bool change) { if (change) value = "48 8B 05 AA BB CC DD"; return value; }
    public static int Loop(bool repeat) { var text = "48 8B 05 AA BB CC DD"; while (repeat) { text = "90 90 90 90 90"; repeat = false; } return ScanText(text, "label"); }
    static string Recursive(string value) => Recursive(value);
    public static int Recursion() => ScanText(Recursive("48 8B 05 AA BB CC DD"), "label");
    public static string Duplicate(int value) => "48 8B 05 AA BB CC DD";
    public static string Duplicate(string value) => "48 8B 05 AA BB CC DD";
}
