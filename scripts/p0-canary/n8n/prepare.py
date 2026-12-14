import json,re,sys
for idx, source in enumerate(sys.argv[1:], start=2):
    w=json.load(open(source))
    w={k:w[k] for k in ('nodes','connections','settings','name')}
    w.update(id=f'P0MockWorkflow0{idx}',active=False)
    for n in w['nodes']:
        if n['type']=='n8n-nodes-base.scheduleTrigger':
            n.update(type='n8n-nodes-base.executeWorkflowTrigger', typeVersion=1.1,
                     parameters={'inputSource':'passthrough'})
        p=n['parameters']
        if n['type']=='n8n-nodes-base.postgres':
            n['credentials']={'postgres':{'id':'P0MockPostgres01','name':'P0 isolated PostgreSQL'}}
        if n['type']=='n8n-nodes-base.httpRequest':
            u=p['url']
            p['url'], count=re.subn(r'https?://[^/\x27" ]+','http://mock:8081',u)
            assert count == 1 and 'http' not in p['url'].replace('http://mock:8081','')
            n.pop('credentials',None)
            p['authentication']='none'
            p.pop('genericAuthType',None)
            p.pop('nodeCredentialType',None)
            p['sendHeaders']='dataforseo.com' in u
            p['headerParameters']={'parameters':[{'name':'Authorization','value':'Basic Zml4dHVyZTpmaXh0dXJl'}]}
    json.dump(w,open(f'w{idx}.json','w'))
