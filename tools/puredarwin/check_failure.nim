import std/sysrand

{.compile: "entropy_failure.c".}
for size in [1, 256, 257]:
  var buffer = newSeq[byte](size)
  doAssert not buffer.urandom()
  var raised = false
  try:
    discard urandom(size)
  except OSError:
    raised = true
  doAssert raised
echo "injected OS failure refused"
