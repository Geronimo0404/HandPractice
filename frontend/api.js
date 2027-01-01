// Sole frontend gateway for HandPractice v1 local service.
const HandPracticeAPI = (() => {
  const post = async (path, body, keepalive=false) => {
    const resp = await fetch(path, {
      method: 'POST', keepalive,
      headers: {'Content-Type':'application/json',
        'X-Local':document.querySelector('meta[name=local]').content},
      body: JSON.stringify(body)
    });
    const result = await resp.json();
    if (result.error) throw Error(result.error);
    if (!resp.ok) throw Error('本地服务请求失败');
    return result;
  };
  const json = async (path) => (await fetch(path)).json();
  return Object.freeze({
    compile: body => post('/compile',body),
    poll: body => post('/poll',body),
    priority: body => post('/priority',body),
    cancel: (body,keepalive=false) => post('/cancel',body,keepalive),
    saveProject: body => post('/save-project',body),
    openProject: body => post('/open-project',body),
    remember: body => post('/remember',body),
    resume: piece => post('/resume',{piece}),
    pieces: (body={}) => post('/pieces',body),
    checkpoint: (body,keepalive=false) => post('/checkpoint',body,keepalive),
    resource: key => json(key+'.json'),
    banks: () => json('banks.json')
  });
})();
