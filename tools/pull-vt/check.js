// Offline controls. No requests go to polkit.
const assert = require("assert/strict");
const fs = require("fs");
const vm = require("vm");
const dir = process.argv[2];
let rule, calls = 0, answer = "1234\n";
const polkit = {
    addRule(fn) { rule = fn; },
    Result: { YES: "yes" },
    spawn(args) {
        assert.deepEqual(Array.from(args), [dir + "/controller"]);
        calls++;
        if (answer === null) throw new Error("no controller");
        return answer;
    }
};
vm.runInNewContext(fs.readFileSync(dir + "/seat.rules", "utf8"), {polkit});
const action = {id: "org.freedesktop.login1.chvt"};
const subject = {user: "niltempus", pid: 1234, active: false, local: false};
assert.equal(rule({id: "org.freedesktop.policykit.exec"}, subject), undefined);
assert.equal(rule(action, {...subject, user: "other"}), undefined);
assert.equal(rule(action, {...subject, pid: -1}), undefined);
assert.equal(calls, 0);
assert.equal(rule(action, subject), "yes");
assert.equal(rule(action, {...subject, pid: 1235}), undefined);
for (answer of [null, "", "12\n", "1234\n1235\n", "1234x\n", " 1234\n"]) {
    assert.equal(rule(action, subject), undefined);
}
console.log("PASS controller only, other users, PIDs, actions and missing or malformed replies deferred");
