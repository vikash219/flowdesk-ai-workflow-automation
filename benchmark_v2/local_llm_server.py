"""Loopback-only JSON chat-completions adapter for actual local Qwen inference.
Development smoke tool, NOT a hosted/provider-compatible production server."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import argparse, hashlib, json
from llama_cpp import Llama
p=argparse.ArgumentParser()
p.add_argument("--model",required=True);p.add_argument("--port",type=int,default=8767);p.add_argument("--threads",type=int,default=4)
a=p.parse_args()
with open(a.model,"rb") as f:sha=hashlib.file_digest(f,"sha256").hexdigest()
m=Llama(model_path=a.model,n_ctx=2048,n_threads=a.threads,n_batch=128,seed=42,n_gpu_layers=0,verbose=False)
class Handler(BaseHTTPRequestHandler):
 def respond(self,status,data):
  raw=json.dumps(data).encode();self.send_response(status);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw)
 def do_GET(self):
  if self.path=="/health":self.respond(200,{"model":m.metadata.get("general.name"),"sha256":sha})
  else:self.respond(404,{"error":"unsupported"})
 def do_POST(self):
  if self.path!="/v1/chat/completions":return self.respond(404,{"error":"unsupported"})
  try:
   size=int(self.headers.get("Content-Length","0"))
   if not 0<size<=20000:return self.respond(413,{"error":"size"})
   b=json.loads(self.rfile.read(size));messages=b["messages"]
   if not isinstance(messages,list) or len(messages)!=2 or [x.get("role") for x in messages]!=["system","user"] or any(not isinstance(x.get("content"),str) for x in messages):raise ValueError("Expected system/user messages")
   r=m.create_chat_completion(messages=messages,temperature=0,max_tokens=min(int(b.get("max_completion_tokens",100)),100),response_format={"type":"json_object"})
   self.respond(200,r)
  except Exception as e:self.respond(400,{"error":type(e).__name__})
HTTPServer(("127.0.0.1",a.port),Handler).serve_forever()
