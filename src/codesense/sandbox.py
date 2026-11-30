import socket
import json


import docker
from fastapi import FastAPI, HTTPException

app = FastAPI(title="CodeSense syntax verification")


@app.post("/check")
def check(files: dict[str,str]):
    data = json.dumps(files).encode()
    if len(data)>40_000_000:
        raise HTTPException(413,"Snapshot too large")
    client=docker.from_env(timeout=15)
    container=client.containers.create("codesense-runner:local",stdin_open=True,network_disabled=True,read_only=True,
        cap_drop=["ALL"],security_opt=["no-new-privileges"],pids_limit=16,mem_limit="192m",
        nano_cpus=500_000_000, user="65534:65534",labels={"codesense.role":"syntax-check"})
    try:
        with container.attach_socket(params={"stdin":1,"stream":1}) as stream:
            container.start()
            channel = stream._sock
            channel.settimeout(12)
            channel.sendall(data)
            channel.shutdown(socket.SHUT_WR)
        outcome=container.wait(timeout=12)
        if outcome["StatusCode"]!=0:
            raise HTTPException(502,"Syntax check failed")
        return json.loads(container.logs(stdout=True,stderr=False))
    finally:
        container.remove(force=True)
        client.close()
