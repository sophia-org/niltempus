import std/sysrand

for size in [0, 1, 255, 256, 257, 513, 1024]:
  var dest = newSeq[byte](size)
  doAssert dest.urandom()
echo "OS random calls passed"
