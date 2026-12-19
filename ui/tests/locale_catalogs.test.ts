import assert from "node:assert/strict";
import {test} from "node:test";
import {appLabels} from "../src/i18n/app.ts";
import {agentChatLabels} from "../src/i18n/agent-chat.ts";
import {menuLabels} from "../src/i18n/menus.ts";
import {panelLabels} from "../src/i18n/panels.ts";
import {preferenceLabels} from "../src/i18n/preferences.ts";
import {workbenchLabels} from "../src/i18n/workbench.ts";

function params(value:string) {
  return [...value.matchAll(/\{([a-zA-Z][\w-]*)\}/g)].map(m=>m[1]).sort().join(",");
}
for(const [name,table] of Object.entries({agentChatLabels,appLabels,menuLabels,panelLabels,preferenceLabels,workbenchLabels})){
  test(name + " uses four complete, placeholder-compatible translations per key",()=>{
    assert.ok(Object.keys(table).length);
    for(const [source,row] of Object.entries(table)){
      assert.equal(row.length,4,source);
      for(const localized of row){
        assert.ok(localized.trim(),source);
        assert.equal(params(localized),params(source),source);
      }
    }
  });
}
