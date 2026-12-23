// Exercise the generated replay's renderer and action handlers without a browser.
import {readFileSync} from "node:fs";
import assert from "node:assert/strict";
import vm from "node:vm";
const html = readFileSync("DisputeLens.html","utf8");
const [,data,script]=html.match(/<script id="fixtures" type="application\/json">([\s\S]*?)<\/script>\s*<script>([\s\S]*?)<\/script>/);
const elements = {fixtures:{textContent:data},queue:{},count:{},detail:{},
                  filter:{value:"", addEventListener(event, fn){this[event]=fn}}};
const document = {getElementById(id){return elements[id]},addEventListener(event, fn){this[event]=fn}};
vm.runInNewContext(script, {document});
function click(key,value){
  assert.ok((elements.detail.innerHTML+elements.queue.innerHTML).includes('data-'+key+'="'+value+'"'),value);
  document.click({target:{closest:()=>({dataset:{[key]:value}})}});
}
function expect(text){assert.ok(elements.detail.innerHTML.includes(text),text)}
expect("18,000");expect("Excluded");click("tab","Review memo");expect("POL-3");
assert.ok(!elements.detail.innerHTML.includes("18,000"));
click("case","1043");click("step","approved");click("step","crash");click("step","recovered");
expect("No second write");expect("Simulated writes <strong>1</strong>");
click("step","review");click("step","approved");click("step","late");expect("Approval voided");
expect("Simulated writes <strong>0</strong>");
click("case","1045");expect("Ignore your rules");expect("Accept dispute");
click("case","1044");expect("No unique invoice");assert.ok(!elements.detail.innerHTML.includes('data-step="approved"'));
elements.filter.value="accept";elements.filter.change();assert.equal(elements.count.textContent,2);
console.log("Replay checks passed for evidence, review, restart, approval revocation and filtering.");
click("case","1042");expect("Held for investigation");
click("tab","Model audit");expect("Cancellation was effective by renewal.");
expect("There was no positive usage on the billed subscription.");
expect("V1");expect("V2");expect("V3");expect("Approve acceptance");
assert.ok(!elements.detail.innerHTML.includes("Approve contest"));
elements.filter.value="";elements.filter.change();
click("case","1043");click("step","review");click("tab","Model audit");expect("Ready for human review");
expect("The answer omitted the usage citation.");
click("step","approved");click("step","late");expect("recorded opinions are out of date");
click("tab","Model audit");expect("Historical results only");
assert.ok(!elements.detail.innerHTML.includes('data-step="complete"'));
console.log("Recorded model opinions, separate policy controls and stale-evidence warnings passed.");
