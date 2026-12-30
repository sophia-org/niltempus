## Disposable peer for --rejection-check. Use Hagia's policy loop and the
## SDK, changing only the first focus action before the SDK encodes it.
import std/[net, nativesockets, os]
when defined(sophiaPolicy9p):
  import types/policy_environment
else:
  import config/[policy_candidate, profile]
import sophia/[policy_loop, policy_transport, policy_wire, wm_file_wire]
import types/[config_values, session]

proc rejectFirstAction(wire: var PolicyWire) =
  let submit = wire.submitProjection
  var sent = false
  wire.submitProjection = proc(
      request: ProjectionRequest, transaction: uint64, projection: PolicyProjection
  ): ProjectionCompletion {.gcsafe.} =
    if sent or request.connectionEpoch != 1 or
        request.cause.kind != ProjectionCauseKind.action:
      return submit(request, transaction, projection)
    sent = true
    var invalid = projection
    # Valid wire shape, but the surface has no such state generation.
    inc invalid.outputs[0].placements[0].stateGeneration
    result = submit(request, transaction, invalid)
    if result.outcome.kind != ProjectionOutcomeKind.rejectedInvalid:
      fail("expected a rejected projection")

proc run() =
  if paramCount() != 0 or existsEnv("SOPHIA_WM_9P_SOCKET") or
      existsEnv("SOPHIA_WM_SOCKET"):
    fail("private WM launch cannot select a socket path")
  when defined(sophiaPolicy9p):
    for name in policyEnvironmentNames:
      if existsEnv(name.sophia) or existsEnv(name.legacy):
        fail("private WM launch cannot select policy files")
  let auth = getEnv("SOPHIA_LAUNCH_AUTH_FD").launchAuthenticationFd()
  let role = getEnv("PROBE_ROLE_FD").launchAuthenticationFd()
  if auth == role:
    fail("private WM launch needs two distinct streams")
  let handle = SocketHandle(role)
  if not setInheritable(handle, false):
    fail("cannot protect the WM stream across exec")
  let socket = newSocket(handle, AF_UNIX, SOCK_STREAM, IPPROTO_IP)
  when defined(sophiaPolicy9p):
    var candidate: AuthorityCandidate
    var wire = socket.fileWire(
      requestProfileActivation = true,
      launchAuthFd = auth,
      privatePolicy = addr candidate,
    )
  else:
    let candidate = loadAuthorityCandidate(
      getEnv("SOPHIA_WM_POLICY_CANDIDATE"), ProfileAuthority.policy
    )
    let settings = candidate.policyCandidateSettings()
    var wire = socket.fileWire(
      requestProfileActivation = true,
      requestPointerFocus = settings.focusFollowsMouse,
      requestOutputAssignments = settings.workspaceAssignments.len > 0,
      launchAuthFd = auth,
    )
  try:
    wire.rejectFirstAction()
    wire.runActivatedPolicy(candidate)
  finally:
    wire.close()

try:
  run()
except CatchableError as error:
  stderr.writeLine(error.msg)
  quit(1)
