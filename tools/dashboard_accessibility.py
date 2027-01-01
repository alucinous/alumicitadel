"""Targeted accessibility checks against a real Chromium page.

These checks are not a full WCAG audit or screen-reader test. They deliberately
inspect synthetic fixture UI only, and report counts rather than page content.
"""

DOM_CHECKS = r"""() => {
  const errors=[];
  const visible=e=>e.getClientRects().length>0 &&
    getComputedStyle(e).visibility==='visible' &&
    !e.closest('[hidden],[inert]') &&
    ![...document.querySelectorAll('details:not([open])')].some(d=>d.contains(e)&&e!==d&&!d.querySelector('summary')?.contains(e));
  const nodes=[...document.querySelectorAll('*')].filter(visible);
  const ids=[...document.querySelectorAll('[id]')].map(e=>e.id);
  if(new Set(ids).size!==ids.length)errors.push('duplicate-id');
  if(!document.documentElement.lang)errors.push('document-language');
  if(document.querySelectorAll('main').length!==1)errors.push('main-landmark');
  for(const e of nodes.filter(e=>e.matches('a[href^="#"]'))){
    const target=document.getElementById(e.getAttribute('href').slice(1));
    if(!target||!visible(target)||target.tabIndex!==-1)errors.push('navigation-target');
  }
  let prior=0;
  for(const e of nodes.filter(e=>/^H[1-6]$/.test(e.tagName))){
    const level=Number(e.tagName[1]);
    if(level>prior+1)errors.push('heading-level');
    prior=level;
  }
  const rgb=value=>{const m=value.match(/^rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\)$/);return m?[+m[1],+m[2],+m[3],m[4]===undefined?1:+m[4]]:null;};
  const luminance=c=>c.slice(0,3).map(v=>v/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4).reduce((sum,v,i)=>sum+v*[.2126,.7152,.0722][i],0);
  const background=e=>{
    for(let at=e;at;at=at.parentElement){const color=rgb(getComputedStyle(at).backgroundColor);if(color&&color[3]===1)return color;if(color&&color[3]!==0)return null;}
    return [255,255,255,1];
  };
  let contrastChecked=0;
  for(const e of nodes){
    if(e.closest(':disabled')||e.matches('option,script,style')||!([...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim())||e.matches('input,select,textarea')))continue;
    const style=getComputedStyle(e), fg=rgb(style.color), bg=background(e);
    if(!fg||fg[3]!==1||!bg)continue;
    const a=luminance(fg), b=luminance(bg), ratio=(Math.max(a,b)+.05)/(Math.min(a,b)+.05);
    const px=parseFloat(style.fontSize), bold=parseInt(style.fontWeight)>=700;
    contrastChecked++;
    if(ratio+1e-6<(px>=24||(bold&&px>=18.66)?3:4.5))errors.push('text-contrast:'+e.tagName+':'+ratio.toFixed(2));
  }
  if(document.documentElement.scrollWidth>window.innerWidth)errors.push('horizontal-overflow');
  return {errors,contrastChecked};
}"""


def verify_accessibility(dom, ax_nodes, *, expected_profile_ids=()):
    if dom["errors"] or dom["contrastChecked"] < 5:
        raise AssertionError(f"Targeted DOM accessibility check failed: {dom}")
    controls = {"button", "link", "textbox", "combobox", "spinbutton",
                "searchbox", "DisclosureTriangle", "checkbox", "radio"}
    exposed = [x for x in ax_nodes if not x.get("ignored", True)]
    named = []
    for node in exposed:
        role = node.get("role", {}).get("value")
        if role in controls:
            name = node.get("name", {}).get("value", "")
            if not name.strip():
                raise AssertionError(f"Unnamed accessible control: {role}")
            named.append(name)
    if len(named) < 3:
        raise AssertionError("Accessibility tree did not expose expected controls")
    for agent in expected_profile_ids:
        for label in ("Token allowance (optional) for ", "Ollama override (optional) for "):
            if named.count(label + agent) != 1:
                raise AssertionError("Missing or ambiguous agent-specific control")
    return {"named_controls": len(named), "contrast_samples": dom["contrastChecked"]}
