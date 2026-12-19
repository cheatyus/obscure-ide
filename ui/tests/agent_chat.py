"""Chat built UI: explicit endpoint/model choice, isolated history and real controls."""
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from context_menu import served
from workspace import FIXTURE


MOCK = FIXTURE + r"""
const api=window.pywebview.api;
const state=window.chatFixture={calls:[], models:[], docs:[], cancels:[], registrations:[], removed:[], local:0};
const agentRows=[
  {id:'codex',label:'Codex',available:false,detail:'Integração não configurada.',supportsDefault:false},
  {id:'anthropic-api',label:'Claude API',available:true,detail:'API disponível.',supportsDefault:true},
  {id:'antigravity-acp',label:'Antigravity ACP',available:false,detail:'ACP indisponível.',supportsDefault:false},
  {id:'custom-opt',label:'API de teste',available:true,detail:'API local.',supportsDefault:false,
    custom:true,baseUrl:'http://127.0.0.1:8112/v1',manualModel:true},
];
const skills=Array.from({length:4},(_,i)=>({id:'skill-'+i,label:'Skill '+i}));
const streams=new Map();
api.agent_chat_providers=()=>{state.local++;return ok(agentRows);};
api.agent_chat_models=id=>{state.models.push(id);return ok([{id:'real-provider-id',label:'Modelo listado'}]);};
api.agent_chat_skills=()=>ok(skills);
api.agent_chat_add_skill=()=>ok({id:'added',label:'Skill adicionada'});
api.agent_chat_remove_skill=id=>{state.removed.push(id);return ok(true);};
api.agent_chat_add_provider=(label,baseUrl,model,needsKey)=>{
  state.registrations.push({label,baseUrl,model,needsKey});
  const row={id:'new-provider',label,baseUrl,preferredModel:model,manualModel:true,custom:true,
           available:true,detail:'API cadastrada.',supportsDefault:!model};
  agentRows.push(row);return ok(row);
};
api.agent_chat_remove_provider=id=>{const i=agentRows.findIndex(row=>row.id===id);if(i>=0)agentRows.splice(i,1);return ok(true);};
api.agent_chat_docs=query=>{state.docs.push(query);return ok('Referência segura '+query);};
api.agent_chat_start=(provider,model,history,skills)=>{
  state.calls.push({provider,model,history,skills});
  const prompt=history.at(-1).text;
  if(prompt==='cancelar no diálogo') return ok(null);
  const id='run-'+state.calls.length;
  streams.set(id,{prompt,cancelled:false});
  return ok({id});
};
api.agent_chat_poll=(id,after)=>{
  const s=streams.get(id);
  if(s.cancelled)return ok({chunks:[],next_cursor:after,status:'cancelled'});
  if(s.prompt==='Pausar este envio')return ok({chunks:after?[]:[{seq:1,text:'Parte local visível'}],next_cursor:1,status:'running'});
  if(!after)return ok({chunks:[{seq:1,text:'**Resposta** segura. '}],next_cursor:1,status:'running',has_more:true});
  return ok({chunks:[{seq:1,text:'**Resposta** segura. '},{seq:2,text:'![remota](https://example.invalid/remote.png) <script>alert("fixture")</script> [link](https://example.invalid/)'}],next_cursor:2,status:'complete'});
};
api.agent_chat_cancel=id=>{state.cancels.push(id);streams.get(id).cancelled=true;return ok({cancelled:true});};
"""


def option(page,pane,label,value):
    pane.get_by_role("button",name=label,exact=True).click()
    page.get_by_role("listbox",name=label,exact=True).get_by_role("option",name=value,exact=False).click()


def test():
    with served() as url,sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),
                                  headless=True,args=["--disable-dev-shm-usage","--no-sandbox"])
        page=browser.new_page(viewport={"width":1120,"height":740},device_scale_factor=1.25,locale="pt-BR")
        page.set_default_timeout(8000)
        errors=[]
        requests=[]
        page.on("pageerror",lambda exc:errors.append(str(exc)))
        page.on("request",lambda request:requests.append(request.url))
        page.add_init_script(MOCK)
        page.goto(url)
        page.locator("[data-obscure-ready=true]").wait_for()
        page.get_by_role("button",name="Abrir pasta",exact=True).first.click()
        assert page.evaluate("chatFixture.local+chatFixture.models.length+chatFixture.calls.length")==0
        tree=page.locator(".tree")
        tree.get_by_role("button",name="alpha.txt",exact=True).click(button="right")
        root=page.locator("[data-context-menu][data-menu-depth='0']")
        submenu=page.locator("[data-context-menu][data-menu-depth='1']")
        root.get_by_role("menuitem",name="Ferramentas",exact=True).click()
        submenu.get_by_role("menuitem",name="Rascunho de chat",exact=True).click()
        pane=page.get_by_role("region",name="Chat de agentes",exact=True)
        prompt=pane.get_by_role("textbox",name="Mensagem do chat",exact=True)
        send=pane.get_by_role("button",name="Enviar mensagem",exact=True)
        expect(pane.get_by_text("Referências locais (não enviadas)",exact=True)).to_be_visible()
        expect(pane.get_by_role("button",name="Retirar alpha.txt",exact=True)).to_be_visible()

        picker=pane.get_by_role("button",name="Modelo de chat",exact=True)
        picker.click()
        expect(page.get_by_role("listbox",name="Modelo de chat").get_by_role("option",name="Codex",exact=False)).to_have_attribute("aria-disabled","true")
        page.keyboard.press("Escape")
        prompt.fill("Rascunho conservado")
        assert picker.bounding_box()["height"] <= 34
        expect(pane.get_by_text("Integração não configurada.",exact=True)).to_have_count(0)
        expect(pane.get_by_text("Documentação via MCP",exact=True)).to_have_count(0)
        expect(pane.get_by_text("Agentes e skills locais",exact=True)).to_have_count(0)
        page.get_by_role("button",name="Fechar Chat",exact=True).click()
        expect(pane).to_be_hidden()
        page.get_by_role("button",name="Abrir Chat",exact=True).click()
        expect(prompt).to_have_value("Rascunho conservado")
        option(page,pane,"Modelo de chat","API de teste")
        expect(send).to_be_disabled()
        assert page.evaluate("chatFixture.models.length+chatFixture.calls.length")==0
        option(page,pane,"Modelo de chat","Consultar modelos no provedor")
        page.wait_for_function("chatFixture.models.includes('custom-opt')")
        option(page,pane,"Modelo de chat","Modelo listado")

        page.get_by_role("button",name="Configurar conexões",exact=True).click()
        settings=page.get_by_role("dialog",name="Preferências",exact=True)
        settings.get_by_text("Agentes e skills locais",exact=True).click()
        for i in range(3):
            settings.get_by_role("checkbox",name=f"Skill {i}",exact=True).check()
        expect(settings.get_by_role("checkbox",name="Skill 3",exact=True)).to_be_disabled()
        expect(settings.get_by_text("http://127.0.0.1:8112/v1",exact=True)).to_be_visible()
        close_settings=settings.get_by_role("button",name="Fechar preferências",exact=True)
        close_settings.click()
        expect(pane.locator("[data-agent-chat-recipient]")).to_have_attribute("data-agent-chat-recipient","custom-opt")
        expect(picker).to_contain_text("API de teste · Modelo listado")
        expect(pane.get_by_text("http://127.0.0.1:8112/v1",exact=True)).to_have_count(0)
        prompt.fill("Rascunho conservado")
        prompt.press("Shift+Enter")
        expect(prompt).to_have_value("Rascunho conservado"+chr(10))
        assert page.evaluate("chatFixture.calls.length")==0
        prompt.fill("Rascunho conservado")
        prompt.evaluate("""el=>el.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,isComposing:true}))""")
        assert page.evaluate("chatFixture.calls.length")==0
        prompt.press("Enter")
        reply=pane.locator("[data-agent-turn='complete']")
        expect(reply).to_have_count(1)
        expect(reply.locator(".agent-chat-markdown strong")).to_have_text("Resposta")
        assert not reply.locator("a,img,iframe,script").count()
        assert not any("example.invalid" in r for r in requests)
        assert page.evaluate("chatFixture.calls[0]")=={
          "provider":"custom-opt","model":"real-provider-id",
          "history":[{"role":"user","text":"Rascunho conservado"}],"skills":["skill-0","skill-1","skill-2"]
        }

        prompt.fill("Pausar este envio")
        prompt.press("Control+Enter")
        expect(pane.get_by_text("Parte local visível",exact=True)).to_be_visible()
        pane.get_by_role("button",name="Interromper resposta",exact=True).click()
        expect(pane.get_by_text("Resposta interrompida.",exact=True)).to_be_visible()
        prompt.fill("Novamente")
        send.click()
        expect(reply).to_have_count(2)
        payload=page.evaluate("chatFixture.calls[2].history")
        assert [row["role"] for row in payload]==["user","assistant","user"]
        assert "Pausar este envio" not in str(payload) and "Parte local visível" not in str(payload)
        assert payload[-1]["text"]=="Novamente"

        option(page,pane,"Modelo de chat","Claude API")
        prompt.fill("cancelar no diálogo")
        send.click()
        page.wait_for_function("chatFixture.calls.length===4")
        expect(prompt).to_have_value("cancelar no diálogo")
        expect(send).to_be_enabled()
        assert page.evaluate("chatFixture.calls[3].history")==[{"role":"user","text":"cancelar no diálogo"}]
        assert page.evaluate("chatFixture.calls[3].model === null")
        assert page.evaluate("chatFixture.calls[3].skills") == []
        page.get_by_role("button",name="Configurar conexões",exact=True).click()
        settings.get_by_text("Agentes e skills locais",exact=True).click()
        settings.get_by_role("button",name="Remover skill Skill 2",exact=True).click()
        expect(settings.get_by_role("checkbox",name="Skill 2",exact=True)).to_have_count(0)
        assert page.evaluate("chatFixture.removed")==["skill-2"]
        settings.get_by_text("Agentes e skills locais",exact=True).click()
        settings.get_by_text("Documentação via MCP",exact=True).click()
        settings.get_by_role("textbox",name="Consulta de documentação",exact=True).fill("terminal docs")
        settings.get_by_role("button",name="Buscar documentação",exact=True).click()
        expect(settings.get_by_text("Referência segura terminal docs",exact=True)).to_be_visible()
        assert page.evaluate("chatFixture.docs")==["terminal docs"]
        assert page.evaluate("chatFixture.calls.length")==4
        settings.get_by_text("Documentação via MCP",exact=True).click()

        settings.get_by_role("button",name="API personalizada",exact=True).click()
        form=settings.get_by_role("form",name="Cadastrar provedor",exact=True)
        form.get_by_label("Nome do provedor",exact=True).fill("Proxy sintético")
        form.get_by_label("Endereço base do provedor",exact=True).fill("https://proxy.example.invalid/v1")
        form.get_by_label("ID do modelo inicial (opcional)",exact=True).fill("exato/modelo")
        form.get_by_role("button",name="Cadastrar provedor",exact=True).click()
        expect(form).to_be_hidden()
        expect(settings.get_by_role("textbox",name="ID exato do modelo",exact=True)).to_have_value("exato/modelo")
        close_settings.click()
        expect(picker).to_contain_text("Proxy sintético · exato/modelo")
        expect(pane.get_by_role("textbox",name="ID exato do modelo",exact=True)).to_have_count(0)
        assert page.evaluate("chatFixture.registrations")==[{"label":"Proxy sintético","baseUrl":"https://proxy.example.invalid/v1","model":"exato/modelo","needsKey":True}]
        assert page.evaluate("chatFixture.calls.length")==4
        if path:=os.environ.get("OBSCURE_AGENT_CHAT_SHOT"):
            page.screenshot(path=Path(path))
        assert not errors,errors
        browser.close()
    print("PASS: explicit agent, verified/manual model, local-only file refs, skill caps, streamed safe Markdown, stop, draft, provider history boundary, custom metadata and separate MCP docs")


if __name__=="__main__":
    test()
