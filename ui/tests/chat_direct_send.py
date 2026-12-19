"""Already-authorized ChatGPT loads models and local agents; Send is one explicit click."""
import os
from playwright.sync_api import expect, sync_playwright
from context_menu import served
from workspace import FIXTURE

MOCK=FIXTURE+r"""
const api=window.pywebview.api;
const flow=window.cleanChat={models:[],catalog:0,sends:[],confirm:0};
window.confirm=()=>{flow.confirm++;return false;};
api.agent_chat_providers=()=>ok([
 {id:'openai',label:'OpenAI API',available:false},
 {id:'chatgpt-plan',label:'ChatGPT · plano',available:true,sessionScope:'fixture-account',supportsDefault:false}
]);
api.agent_chat_plan_status=()=>ok({supported:true,active:'fixture-account',accounts:[{id:'fixture-account',connected:true,label:'Fixture'}],connecting:false});
api.agent_chat_models=(key,scope)=>{flow.models.push([key,scope]);return ok([{id:'exact-plan-model',label:'Modelo do plano'}]);};
api.agent_chat_local_catalog=()=>{flow.catalog++;return ok({skills:[{id:"skill-local-test",label:"Teste local"}],agents:[{id:'agent-local-fixture',label:'Agente QA'}]});};
api.agent_chat_skills=()=>ok([]);
api.agent_chat_start=(id,model,history,skills,agent,attachments,session)=>{flow.sends.push({id,model,history,agent,attachments,session});return ok({id:'run1'});};
api.agent_chat_poll=()=>ok({chunks:[{seq:1,text:'Funcionou.'}],next_cursor:1,status:'complete'});
"""

with served() as url,sync_playwright() as pw:
    with pw.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),headless=True,args=["--no-sandbox","--disable-dev-shm-usage"]) as browser:
        page=browser.new_page(viewport={"width":1120,"height":740},locale="pt-BR")
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.add_init_script(MOCK)
        page.goto(url)
        page.locator("[data-obscure-ready=true]").wait_for()
        page.get_by_role("button",name="Abrir Chat",exact=True).click()
        chat=page.get_by_role("region",name="Chat de agentes",exact=True)
        page.wait_for_function("cleanChat.models.length===1 && cleanChat.catalog===1")
        assert page.evaluate("cleanChat.models")==[["chatgpt-plan","fixture-account"]]
        expect(chat.get_by_role("button",name="Modelo de chat",exact=True)).to_contain_text("Modelo do plano")
        chat.get_by_role("button",name="Agente local",exact=True).click()
        page.get_by_role("listbox",name="Agente local",exact=True).get_by_role("option",name="Agente QA",exact=False).click()
        prompt=chat.get_by_role("textbox",name="Mensagem do chat",exact=True)
        prompt.fill("Uma mensagem")
        chat.get_by_role("button",name="Enviar mensagem",exact=True).click()
        expect(chat.get_by_text("Funcionou.",exact=True)).to_be_visible()
        assert page.evaluate("cleanChat.confirm")==0
        assert page.evaluate("cleanChat.sends")==[{"id":"chatgpt-plan","model":"exact-plan-model","history":[{"role":"user","text":"Uma mensagem"}],"agent":"agent-local-fixture","attachments":[],"session":"fixture-account"}]
        prompt.fill("/")
        command=chat.get_by_role("listbox",name="Comandos disponíveis",exact=True)
        expect(command.get_by_role("option",name="/skill",exact=False)).to_be_visible()
        prompt.press("Enter")
        expect(prompt).to_have_value("/skill ")
        expect(command.get_by_role("option",name="Teste local",exact=True)).to_be_visible()
        prompt.press("Enter")
        expect(prompt).to_have_value("")
        assert page.evaluate("cleanChat.sends.length")==1
        assert not errors,errors
print("PASS: autorized plan auto models, local agent, one send, no prompt")
