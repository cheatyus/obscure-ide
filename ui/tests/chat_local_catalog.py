"""The right chat picks a local agent and Settings filters the large local catalog."""
import os
from pathlib import Path
import runpy
from playwright.sync_api import expect, sync_playwright
from context_menu import served
chat_fixture=runpy.run_path(str(Path(__file__).with_name('agent_chat.py')),run_name='obscure_test_chat_fixture')
MOCK,option=chat_fixture['MOCK'],chat_fixture['option']

CATALOG = MOCK + r"""
const savedStart=api.agent_chat_start;
api.agent_chat_start=(provider,model,history,skills,agent)=>{
  (state.agentIds??=[]).push(agent);
  return savedStart(provider,model,history,skills);
};
api.agent_chat_local_catalog=()=>ok({
 skills:Array.from({length:224},(_,i)=>({id:'skill-local-'+i,label:'Skill local '+i})),
 agents:['Profile Alpha','Profile Beta'].map((label,i)=>({id:'agent-local-'+i,label})),
});
"""

with served() as url,sync_playwright() as pw:
    browser=pw.chromium.launch(executable_path=os.environ.get("CHROME_PATH","/usr/bin/chromium"),
                               headless=True,args=["--disable-dev-shm-usage","--no-sandbox"])
    page=browser.new_page(viewport={"width":1200,"height":780},locale="pt-BR")
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.add_init_script(CATALOG)
    page.goto(url)
    page.locator("[data-obscure-ready=true]").wait_for()
    page.get_by_role("button",name="Abrir Chat",exact=True).first.click()
    pane=page.get_by_role("region",name="Chat de agentes",exact=True)
    prompt=pane.get_by_role("textbox",name="Mensagem do chat",exact=True)
    option(page,pane,"Agente local","Profile Beta")
    option(page,pane,"Modelo de chat","API de teste")
    option(page,pane,"Modelo de chat","Informar ID do modelo")
    settings=page.get_by_role("dialog",name="Preferências",exact=True)
    settings.get_by_role("textbox",name="ID exato do modelo",exact=True).fill("exact-test")
    settings.get_by_text("Agentes e skills locais",exact=True).click()
    settings.get_by_role("searchbox",name="Buscar no catálogo local").fill("Skill local 223")
    expect(settings.get_by_text("Skill local 223",exact=True)).to_be_visible()
    expect(settings.get_by_text("Skill local 222",exact=True)).to_have_count(0)
    settings.get_by_role("button",name="Fechar preferências",exact=True).click()
    expect(pane.get_by_role("button",name="Agente local",exact=True)).to_contain_text("Profile Beta")
    pane.get_by_role("button",name="Comandos",exact=True).click()
    expect(prompt).to_have_value("/skill ")
    expect(prompt).to_be_focused()
    prompt.fill("/skill Skill local 223")
    prompt.press("Control+Enter")
    expect(prompt).to_have_value("")
    expect(pane.get_by_role("button",name="Skills locais · 1",exact=True)).to_be_visible()
    assert page.evaluate("chatFixture.calls.length")==0
    prompt.fill("Olá do agente local")
    prompt.press("Control+Enter")
    page.wait_for_function("chatFixture.calls.length===1")
    assert page.evaluate("chatFixture.agentIds[0]")=="agent-local-1"
    assert page.evaluate("chatFixture.calls[0].skills")==["skill-local-223"]
    assert not errors,errors
    browser.close()
print("PASS: right panel, local agent and 224th skill, slash stays local, precise context on send")
