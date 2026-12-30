// Exercise both authorization decisions without a bus or a real login.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const read = name => fs.readFileSync(__dirname + "/../default-login/" + name, "utf8");
const id = "niltempus-1234567890abcdefabcd";
const program = "/opt/sophia-niltempus-desktop/releases/" + id + "/bin/sophia-pull-login";
const xml = read("login.policy").replaceAll("@id@", id);
assert.ok(xml.includes('id="org.sophia.login.' + id + '"'));
assert.ok(xml.includes('key="org.freedesktop.policykit.exec.path">' + program + '</annotate>'));
for (const scope of ["any", "inactive", "active"])
    assert.ok(xml.includes("<allow_" + scope + ">no</allow_" + scope + ">"));
let rule;
const polkit = {Result: {YES: true, NO: false}, addRule(fn) { rule = fn; }};
vm.runInNewContext(read("login.rules").replaceAll("@id@", id), {polkit});
const decision = (subject, details, name = id) => rule({
    id: "org.sophia.login." + name,
    lookup: key => ({user: "root", program, ...details})[key]
}, {local: true, active: true, user: "niltempus", ...subject});
assert.equal(decision(), true);
for (const who of [{local: false}, {active: false}, {user: "other"}])
    assert.equal(decision(who), false);
for (const what of [{user: "other"}, {program: program + "-old"}, {program: "/bin/sh"}])
    assert.equal(decision({}, what), false);
assert.equal(decision({}, {}, "previous"), undefined);
