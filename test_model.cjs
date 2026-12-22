const fs = require("node:fs"),
  vm = require("node:vm"),
  assert = require("node:assert/strict"),
  path = require("node:path");
const html = fs.readFileSync(path.join(__dirname, "index.html"), "utf8");
const [json, script] = [
  ...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g),
].map((m) => m[1]);
const nodes = new Map();
const node = (s) => {
  if (!nodes.has(s))
    nodes.set(s, {
      innerHTML: "",
      textContent: "",
      classList: { add() {}, remove() {} },
    });
  return nodes.get(s);
};
const context = {
  document: {
    getElementById: () => ({ textContent: json }),
    querySelector: node,
    addEventListener() {},
  },
  localStorage: {
    getItem() {
      return null;
    },
    setItem() {},
  },
  location: { hash: "" },
  window: { addEventListener() {} },
  console,
  setTimeout,
  clearTimeout,
};
vm.createContext(context);
vm.runInContext(script, context);
vm.runInContext(
  `
function assertEqual(a,b){if(a!==b)throw Error(a+' != '+b)}
assertEqual(sum(simulate(50,50),d=>d.added),1884);
assertEqual(sum(simulate(25,50),d=>d.added),939);
assertEqual(sum(simulate(100,100),d=>d.added),3771);
assertEqual(sum(simulate(100,0),d=>d.added),0);
assertEqual(plans().combined,50);assertEqual(plans().ordinary,25);
state.supply.delivery='2027-01-22';assertEqual(plans().combined,25);
state.supply.pickup='2027-01-24';assertEqual(plans().combined,0);
state=seed();state.approved={type:'ordinary',limit:25,used:0};assertEqual(bookingCapacity(state.requests[1]),0);
state.approved={type:'combined',limit:50,used:0};assertEqual(bookingCapacity(state.requests[1]),25);
for(let route of Object.keys(pages)){location.hash='#'+route;render();if(!document.querySelector('#page').innerHTML.includes('h1')) throw Error('Render failed: '+route)}
`,
  context,
);
console.log("Model and view rendering checks passed.");
