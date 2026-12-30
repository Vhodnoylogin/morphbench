// Exercise v1 request IDs, routing and error propagation independently of host semantics.
const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const methods = JSON.parse(fs.readFileSync(0, "utf8"));
const messages = [], listeners = {};
const parent = {postMessage: message => messages.push(message)};
const window = {parent, setTimeout, clearTimeout, addEventListener: (key, fn) => listeners[key] = fn};
vm.runInNewContext(fs.readFileSync(process.argv[2], "utf8"), {window});
const sdk = window.MorphbenchAddon;
function send(request, reply, source = parent) {
    listeners.message({source, data: {type: "morphbench-addon:response", apiVersion: 1,
        id: request.id, ...reply}});
}
async function exercise() {
    const pending = methods.map((method, i) => sdk.request(method, {probe: i}));
    assert.equal(new Set(messages.map(x => x.id)).size, methods.length);
    for (const m of messages.splice(0).reverse()) {
        assert.equal(m.type, "morphbench-addon:request");
        assert.equal(m.apiVersion, 1);
        assert.equal(m.method, methods[m.params.probe]);
        send(m, {result:"spoof"}, {});
        send(m, {result:m.method});
    }
    assert.deepEqual(await Promise.all(pending), methods);
    for (const method of methods) {
        await assert.rejects(sdk.request(method, []), {code:"invalidParams"});
        for (const [reply, code] of [[{apiVersion:2}, "incompatibleApi"], [{}, "invalidResponse"],
                                      [{error:{code:"staleRevision", message:"stale"}}, "staleRevision"]]) {
            const check = assert.rejects(sdk.request(method), {code});
            send(messages.shift(), reply);
            await check;
        }
    }
    assert.equal(messages.length, 0);
}
exercise().catch(error => {console.error(error); process.exitCode = 1;});
