import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(channel=os.environ.get("TEST_BROWSER_CHANNEL", "msedge") or None, timeout=15000)
    page = browser.new_page()
    page.goto(os.environ.get("TEST_BASE_URL", "http://127.0.0.1:5173"))
    page.evaluate("""async () => {
      const {createApp, h, reactive} = await import('/node_modules/.vite/deps/vue.js')
      const {default: Select} = await import('/src/components/common/AppSelect.vue')
      window.selectState = reactive({value:'c',options:[{value:'a',label:'Alpha'},{value:'b',label:'Beta'},{value:'c',label:'Charlie'}]})
      const root=document.createElement('div');root.id='select-probe';root.style='position:fixed;top:200px;left:20px;width:250px;z-index:99999';document.body.append(root)
      createApp({render:()=>h(Select,{modelValue:selectState.value,options:selectState.options,'onUpdate:modelValue':v=>selectState.value=v})}).mount(root)
    }""")
    trigger = page.locator("#select-probe button[role=combobox]")
    trigger.click()
    expect(page.get_by_role("option")).to_have_count(3)
    page.evaluate("selectState.options=[{value:'a',label:'Alpha'}]")
    trigger.press("Enter")
    assert page.evaluate("selectState.value") == "a"
    trigger.click()
    page.evaluate("selectState.options=[]")
    expect(trigger).to_have_attribute("aria-expanded", "false")
    page.evaluate("selectState.options=[{value:'a',label:'Alpha'},{value:'b',label:'Beta'}]")
    trigger.click()
    page.evaluate("selectState.value='b'")
    trigger.press("Enter")
    assert page.evaluate("selectState.value") == "b"
    output = Path("test-artifacts/enterprise-final")
    output.mkdir(exist_ok=True)
    for width in [1440, 390]:
        page.set_viewport_size({"width": width, "height": 900})
        trigger.click()
        page.screenshot(path=str(output / f"select-{width}.png"))
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        trigger.press("Escape")
    browser.close()
    print("dynamic option removal, empty options, selected synchronization, keyboard and 2 viewport checks passed")
