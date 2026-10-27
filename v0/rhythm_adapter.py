"""Runtime-only hooks; no modification of the teammate's pinned checkout."""
from pathlib import Path
from runtime_adapters import replace_once


def adapt_rhythm(root):
    file=root/'js/experiment.js'
    code=file.read_text(encoding='utf-8')
    for key in ('handHealExperimentParticipants','handHealActiveParticipantId','handHealExperimentTrials'):
        code=code.replace("'"+key+"'","'carebridgeV0_"+key+"'")
    code=replace_once(code,"  const list = listTrials()\n  list.unshift(trial)","  trial.carebridge_session_id = sessionStorage.getItem('carebridgeRhythmRun');\n  const list = listTrials()\n  list.unshift(trial)")
    code=replace_once(code,"  writeJson(TRIALS_KEY, list)\n  return trial","  writeJson(TRIALS_KEY, list)\n  window.dispatchEvent(new CustomEvent('carebridge:rhythm-trial', {detail:trial}));\n  return trial")
    code=replace_once(code,"export function getActiveParticipant() {","export function getActiveParticipant() {\n  if (sessionStorage.getItem('carebridgeRhythmRun') !== sessionStorage.getItem('carebridgeRhythmReady')) return null;")
    code=replace_once(code,'  return getParticipantById(id)',"  const active = getParticipantById(id);\n  return active?.participantId === 'CB-1001' ? active : null;")
    code=replace_once(code,"  refresh()\n\n  return {","  window.addEventListener('carebridge:rhythm-ready', refresh);\n  select.disabled = true;\n  refresh()\n\n  return {")
    file.write_text(code,encoding='utf-8')
    file=root/'pages/settings.html';code=file.read_text(encoding='utf-8')
    for name in ('participantId','participantName'):
        code=replace_once(code,'id="'+name+'"','readonly id="'+name+'"')
    file.write_text(code,encoding='utf-8')
    file=root/'js/constants.js';code=file.read_text(encoding='utf-8')
    for key in ('trainSpeedRate','handHealUserSettings'):code=code.replace("'"+key+"'","'carebridgeV0_"+key+"'")
    file.write_text(code,encoding='utf-8')
    file=root/'js/phone-shell.js';code=file.read_text(encoding='utf-8')
    code="import { bootCareBridge } from './carebridge-bridge.js'\n"+code
    code=replace_once(code,'export function bootPhoneShell() {','export function bootPhoneShell() {\n  bootCareBridge();')
    # Keep the original landscape canvas usable: stack preview below at phone widths.
    code=replace_once(code,'  const minSideW =',"  const compact = window.innerWidth < 1100;\n  const minSideW =")
    code=replace_once(code,'window.innerWidth - padL - padR - minSideW - gap','window.innerWidth - padL - padR - (compact ? 0 : minSideW + gap)')
    code=replace_once(code,'window.innerHeight - padY * 2','window.innerHeight - padY * 2 - (window.innerWidth < 1100 ? 60 : 0)')
    file.write_text(code,encoding='utf-8')
    with (root/'css/common.css').open('a',encoding='utf-8') as out:
        out.write('\n/* CareBridge host: retain landscape canvas, stack camera on mobile. */\n@media(max-width:1099px){html,body{overflow:auto;min-height:100dvh;height:auto}.desktop-stage{flex-direction:column;min-height:100dvh;height:auto;padding-top:60px;align-items:center;gap:18px}.side-panel{width:100%!important;min-width:0!important;max-width:600px;flex:none!important}.side-camera__frame{max-height:240px}}\n.cb-rhythm-bar{position:fixed;z-index:10000;left:0;top:0;right:0;background:#eaf3fe;color:#173c65;padding:10px 14px;font:13px/1.5 sans-serif;display:flex;gap:14px;justify-content:space-between}.cb-rhythm-bar a{color:#0b6ed4}.cb-rhythm-bar button{font:inherit}\n')
    (root/'js/carebridge-bridge.js').write_text((Path(__file__).parent/'portal/assets/rhythm-bridge.js').read_text(encoding='utf-8'),encoding='utf-8')
