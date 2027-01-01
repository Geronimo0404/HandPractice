// A single selected input drives the player. Listening never starts audio.
function setupPractice(owner){
  const ports=$('midiPort'),status=$('midiStatus'),retry=$('midiRetry');
  const wait=owner.wait=new WaitMode(owner);
  wait.revealing=()=>stage.hands.some(h=>h.obj.visible&&h.reveal!=null);
  wait.repaint=()=>{
    if(ready && owner.track===stage.data)
      stage.draw(owner.t,owner.enabled,owner.playing,wait);
  };
  function available(){
    return ready && !document.hidden && $('loading').hidden && !drawer.open &&
      !modal.open && !strip.drag && !(strip.picking&&!strip.selection) &&
      document.activeElement!==$('speed');
  }
  const input=new PianoInput((port,message)=>{
    const choices=input.list();
    ports.replaceChildren();
    if(!port)ports.add(new Option('选择设备',''));
    for(const item of choices)ports.add(new Option(item.name||item.id,item.id));
    ports.value=port?.id||'';
    ports.hidden=!choices.length;
    status.textContent=port?'已连接':message;
    status.classList.toggle('connected',!!port);
    retry.hidden=!!port || message==='正在连接…' || message==='浏览器不支持 MIDI' ||
      message==='当前环境不支持 MIDI' || (input.access && !choices.length);
    if(!port && wait.connected)wait.disconnect();
    if(port){
      wait.connected=true;
      wait.repaint();
    }
  },data=>wait.message(data,available()));
  ports.onchange=()=>{if(ports.value)input.select(ports.value)};
  retry.onclick=()=>input.start();
  window.addEventListener('pagehide',()=>{
    input.stop();
    wait.disconnect();
  });
  window.addEventListener('pageshow',e=>{if(e.persisted)input.start()});
  input.start();
}
