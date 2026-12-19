"""Compiled Chat dock smoke: no workspace, independent editor, Settings, continued streaming."""
import os

from playwright.sync_api import expect, sync_playwright

from context_menu import served
from workspace import FIXTURE


MOCK = FIXTURE + r"""
const agent=window.agentDockFixture={providers:0,starts:[],registrations:[],removed:[],polls:0,finish:false};
let discovered=[];
const api=window.pywebview.api;
api.agent_chat_providers=()=>{agent.providers++;return ok(discovered);};
api.agent_chat_add_provider=(label,baseUrl,model,needsKey)=>{
  agent.registrations.push({label,baseUrl,model,needsKey});
  const row={id:'fake-local',label,baseUrl,preferredModel:model,manualModel:true,
    custom:true,available:true,detail:'Teste local',supportsDefault:false};
  discovered=[row];return ok(row);
};
api.agent_chat_start=(provider,model,history,skills)=>{
  agent.starts.push({provider,model,history,skills});
  return ok({id:'test-stream'});
};
api.agent_chat_poll=(_id,after)=>{
  agent.polls++;
  if(!after)return ok({chunks:[{seq:1,text:'Primeira parte. '}],next_cursor:1,status:'running'});
  if(agent.finish)return ok({chunks:[{seq:2,text:'Resposta concluída.'}],next_cursor:2,status:'complete'});
  return ok({chunks:[],next_cursor:after,status:'running'});
};
api.agent_chat_remove_provider=id=>{
  agent.removed.push(id);discovered=[];return ok(true);
};
api.agent_chat_cancel=()=>ok({cancelled:true});
"""


def rect(locator):
    return locator.evaluate("(el)=>{const r=el.getBoundingClientRect();return [r.x,r.right,r.y,r.bottom];}")


def test():
    with served() as url, sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),
                                  headless=True,args=["--no-sandbox","--disable-dev-shm-usage"])
        page=browser.new_page(viewport={"width":1180,"height":740},device_scale_factor=1.25,locale="pt-BR")
        page.set_default_timeout(8000)
        errors=[]
        page.on("pageerror",lambda exc:errors.append(str(exc)))
        page.add_init_script(MOCK)
        page.goto(url)
        page.locator("[data-obscure-ready=true]").wait_for()
        dock=page.locator("#obscure-chat-dock")
        stage=page.locator(".stage")
        primary=page.locator(".primary-side")
        open_chat=page.get_by_role("button",name="Abrir Chat",exact=True)
        close_chat=page.get_by_role("button",name="Fechar Chat",exact=True)
        settings=page.get_by_role("dialog",name="Preferências",exact=True)
        connect_button=page.get_by_role("button",name="Configurar conexões",exact=True)
        prompt=dock.get_by_role("textbox",name="Mensagem do chat",exact=True)
        send=dock.get_by_role("button",name="Enviar mensagem",exact=True)
        expect(open_chat).to_be_visible()
        expect(dock).to_be_hidden()
        assert page.evaluate("agentDockFixture.providers")==0
        assert not page.locator(".workspace-root-row").count()

        stage_before=rect(stage)
        primary_before=rect(primary)
        open_chat.click()
        expect(close_chat).to_be_visible()
        expect(dock.get_by_text("Nenhum provedor encontrado",exact=True)).to_be_visible()
        expect(dock.get_by_role("heading",name="Chat",exact=True)).to_be_focused()
        assert dock.locator("xpath=ancestor::aside").count()==0
        assert abs(rect(stage)[1]-rect(dock)[0])<1.1 and rect(stage)[1]<stage_before[1]
        assert rect(primary)==primary_before
        assert rect(dock)[0]>=0 and rect(dock)[1]<=1181
        expect(dock.get_by_role("button",name="API personalizada",exact=True)).to_have_count(0)

        connect_button.click()
        expect(settings.get_by_role("button",name="Chat",exact=True)).to_have_attribute("aria-current","page")
        connections=settings.get_by_role("region",name="Conexões",exact=True)
        expect(connections.get_by_text("Nenhum provedor encontrado",exact=True)).to_be_visible()
        connections.get_by_role("button",name="API personalizada",exact=True).click()
        form=connections.get_by_role("form",name="Cadastrar provedor",exact=True)
        form.get_by_label("Nome do provedor",exact=True).fill("API local")
        form.get_by_label("Endereço base do provedor",exact=True).fill("http://127.0.0.1:8080/v1")
        form.get_by_label("ID do modelo inicial (opcional)",exact=True).fill("modelo-fixture")
        form.get_by_role("checkbox",name="Pedir chave na janela do desktop",exact=True).uncheck()
        form.get_by_role("button",name="Cadastrar provedor",exact=True).click()
        expect(form).to_be_hidden()
        assert page.evaluate("agentDockFixture.registrations")==[{
            "label":"API local","baseUrl":"http://127.0.0.1:8080/v1","model":"modelo-fixture","needsKey":False}]
        assert page.evaluate("agentDockFixture.starts")==[]
        settings.get_by_role("button",name="Fechar preferências",exact=True).click()

        prompt.fill("Rascunho sem pasta")
        close_chat.click()
        expect(dock).to_be_hidden()
        expect(open_chat).to_be_focused()
        assert rect(stage)==stage_before
        open_chat.click()
        expect(prompt).to_have_value("Rascunho sem pasta")
        send.click()
        expect(dock.get_by_text("Primeira parte.",exact=False)).to_be_visible()
        close_chat.click()
        polls=page.evaluate("agentDockFixture.polls")
        page.evaluate("agentDockFixture.finish=true")
        page.wait_for_function("(n)=>agentDockFixture.polls>n",arg=polls)
        open_chat.click()
        expect(dock.locator("[data-agent-turn='complete']")).to_contain_text("Resposta concluída.")
        assert len(page.evaluate("agentDockFixture.starts"))==1

        page.get_by_role("button",name="Abrir pasta",exact=True).first.click()
        primary.get_by_role("button",name="alpha.txt",exact=True).click()
        editor=stage.locator(".cm-content")
        expect(editor).to_contain_text("alpha content")
        identity=editor.element_handle()
        close_chat.click()
        open_chat.click()
        assert editor.evaluate("(n,old)=>n===old",identity), "Chat toggle recreated editor DOM"
        expect(editor).to_contain_text("alpha content")
        expect(primary.get_by_role("button",name="alpha.txt",exact=True)).to_be_visible()
        expect(primary.get_by_role("button",name="Painéis do explorador",exact=True)).to_be_visible()
        primary.get_by_role("button",name="Painéis do explorador",exact=True).click()
        expect(page.get_by_role("menuitemcheckbox",name="Rascunho de chat",exact=True)).to_have_count(0)
        page.keyboard.press("Escape")

        # On the normal desktop and the app's narrow minimum both regions stay usable.
        for width,height in ((900,560),(580,420)):
            page.set_viewport_size({"width":width,"height":height})
            page.wait_for_function("([w,h])=>{const r=document.querySelector('#obscure-chat-dock').getBoundingClientRect();return r.right<=w+1&&r.bottom<=h+1}",
                                   arg=[width,height])
            assert rect(stage)[1]-rect(stage)[0]>120, (width,rect(stage))
            expect(close_chat).to_be_in_viewport()
            expect(page.get_by_role("button",name="Ocultar Chat",exact=True)).to_be_in_viewport()
            connect_button.click()
            expect(settings.get_by_role("region",name="Conexões",exact=True)).to_be_visible()
            settings.get_by_role("button",name="Fechar preferências",exact=True).click()
        connect_button.click()
        settings.get_by_role("button",name="Remover provedor API local",exact=True).click()
        expect(settings.get_by_text("Nenhum provedor encontrado",exact=True)).to_be_visible()
        assert page.evaluate("agentDockFixture.removed")==["fake-local"]
        settings.get_by_role("button",name="Fechar preferências",exact=True).click()
        assert not errors,errors
        browser.close()
    print("PASS: Chat beside editor without workspace, empty local API onboarding in Preferences, independent Explorer/editor, retained draft and hidden streaming")


if __name__=="__main__":
    test()
