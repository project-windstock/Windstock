"""
il2cpp_mini_dump.py -- method addresses for chosen classes, straight from global-metadata.dat
(v22) + the iOS Mach-O, no .NET (Il2CppDumper's CoreCLR won't start on macOS 27).

  python3 il2cpp_mini_dump.py <binary> <global-metadata.dat> Class [Class ...]
  python3 il2cpp_mini_dump.py <binary> <metadata> --grep Substring

Prints "Namespace.Class::Method(paramCount) 0xOFFSET" where OFFSET is the VA offset
(VA - 0x100000000), the same numbers il2hook.c uses.

How the addresses are found: every method definition carries a methodIndex into the binary's
Il2CppCodeRegistration.methodPointers[] array. Instead of locating CodeRegistration, the array
is found by an anchor: a method whose address is already known (RpcManager.Recv, lldb-verified
in il2hook.c) is searched for as a 64-bit pointer in the binary; the array base is that hit
minus 8 * Recv's methodIndex. A second known method (N2ServerSend_.Invoke) checks the result.
"""
import struct
import sys

VA_BASE = 0x100000000
ANCHOR = ("RpcManager", "Recv", 0x8fd9a4)
CHECK = ("N2ServerSend_", "Invoke", 0x8ED9EC)

METHOD_SIZE = 56          # Il2CppMethodDefinition v22
M_NAME, M_DECL, M_PCOUNT, M_INDEX = 0, 4, 54, 24


def i32(b, o):
    return struct.unpack_from("<i", b, o)[0]


class Meta:
    def __init__(self, path):
        self.b = b = open(path, "rb").read()
        assert struct.unpack_from("<I", b, 0)[0] == 0xFAB11BAF, "not il2cpp metadata"
        self.version = i32(b, 4)
        self.str_off = i32(b, 0x18)
        self.meth_off, self.meth_size = i32(b, 0x30), i32(b, 0x34)
        self.types_off, self.types_size = i32(b, 0xA0), i32(b, 0xA4)
        self.nmeth = self.meth_size // METHOD_SIZE
        self._s = {}
        self.stride, self.ms_off, self.mc_off = self._layout()

    def s(self, idx):
        r = self._s.get(idx)
        if r is None:
            st = self.str_off + idx
            r = self._s[idx] = self.b[st:self.b.index(b"\0", st)].decode("utf-8", "replace")
        return r

    def method(self, i):
        o = self.meth_off + i * METHOD_SIZE
        return (self.s(i32(self.b, o + M_NAME)), i32(self.b, o + M_DECL),
                i32(self.b, o + M_INDEX), struct.unpack_from("<H", self.b, o + M_PCOUNT)[0])

    def _layout(self):
        """Find the type-definition stride and the methodStart / method_count offsets by
        requiring methods[methodStart .. +count) to all name this type as declaringType."""
        b = self.b
        for stride in range(88, 160, 4):
            if self.types_size % stride:
                continue
            n = self.types_size // stride
            for ms in range(32, stride - 4, 4):
                for mc in range(ms + 4, stride - 1, 2):
                    good = tried = 0
                    for t in range(50, min(n, 650), 7):
                        base = self.types_off + t * stride
                        start = i32(b, base + ms)
                        cnt = struct.unpack_from("<H", b, base + mc)[0]
                        if start < 0 or cnt == 0:
                            continue
                        if start + cnt > self.nmeth or cnt > 2000:
                            good = -1
                            break
                        tried += 1
                        if all(i32(b, self.meth_off + (start + k) * METHOD_SIZE + M_DECL) == t
                               for k in range(cnt)):
                            good += 1
                    if tried > 20 and good == tried:
                        return stride, ms, mc
        raise RuntimeError("type layout not found")

    def types(self):
        n = self.types_size // self.stride
        for t in range(n):
            base = self.types_off + t * self.stride
            yield (t, self.s(i32(self.b, base)), self.s(i32(self.b, base + 4)),
                   i32(self.b, base + self.ms_off), struct.unpack_from("<H", self.b, base + self.mc_off)[0])

    def methods_of(self, name):
        for t, nm, ns, start, cnt in self.types():
            if nm == name:
                for k in range(cnt):
                    yield (ns, nm) + self.method(start + k)


def find_table(meta, binary):
    def mindex(cls, meth):
        for ns, nm, mn, decl, idx, pc in meta.methods_of(cls):
            if mn == meth:
                return idx
        raise KeyError(cls + "." + meth)
    ai = mindex(ANCHOR[0], ANCHOR[1])
    needle = struct.pack("<Q", VA_BASE + ANCHOR[2])
    ci = mindex(CHECK[0], CHECK[1])
    pos = binary.find(needle)
    while pos >= 0:
        base = pos - 8 * ai
        if base >= 0 and struct.unpack_from("<Q", binary, base + 8 * ci)[0] == VA_BASE + CHECK[2]:
            return base
        pos = binary.find(needle, pos + 1)
    raise RuntimeError("methodPointers array not found")


def main(argv):
    binp, metap, *rest = argv
    meta = Meta(metap)
    binary = open(binp, "rb").read()
    table = find_table(meta, binary)
    print(f"# metadata v{meta.version}, type stride {meta.stride}, methodPointers @ file 0x{table:x}")

    def addr(idx):
        if idx < 0:
            return None
        v = struct.unpack_from("<Q", binary, table + 8 * idx)[0]
        return v - VA_BASE if v else None
    if rest and rest[0] == "--grep":
        sub = rest[1]
        for t, nm, ns, start, cnt in meta.types():
            for k in range(cnt):
                mn, decl, idx, pc = meta.method(start + k)
                if sub in mn or sub in nm:
                    a = addr(idx)
                    print(f"{ns}.{nm}::{mn}({pc}) " + (f"0x{a:x}" if a is not None else "-"))
        return 0
    for cls in rest:
        for ns, nm, mn, decl, idx, pc in meta.methods_of(cls):
            a = addr(idx)
            print(f"{ns}.{nm}::{mn}({pc}) " + (f"0x{a:x}" if a is not None else "-"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
