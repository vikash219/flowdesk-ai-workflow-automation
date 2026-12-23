"""Supervised text classifier controls for the SMS and device-routing proxy tasks."""
import argparse,hashlib,json,re,statistics,sys
from pathlib import Path
from sklearn import __version__ as sklearn_version
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline,FeatureUnion
from sklearn.model_selection import GroupShuffleSplit
from sklearn.metrics import accuracy_score,f1_score,classification_report,confusion_matrix
from prepare_extended import checked
def norm(s):return " ".join(s.lower().split())
def main(a):
 sys.path.insert(0,str(Path(a.root).resolve()))
 import engine
 if a.task=="flowdesk":
  values=[v.split("\t",1) for v in re.split(r"\r?\n",checked(a.source,"sms")) if "\t" in v]
  groups=[norm(v[1]) for v in values]
  train_ids,test_ids=next(GroupShuffleSplit(n_splits=1,test_size=.2,random_state=42).split(values,groups=groups))
  train=[(i,values[i][1],values[i][0]) for i in train_ids];test=[(i,values[i][1],values[i][0]) for i in test_ids]
  assert not set(groups[i] for i in train_ids)&set(groups[i] for i in test_ids)
  base=lambda t:"spam" if engine.qualify(t).route=="discard" else "ham"
 else:
  d=json.loads(checked(a.source,"clinc"))
  pos={"sync_device","reset_settings","find_phone","change_language","change_volume","smart_home"};neg={"weather","travel_suggestion","restaurant_reservation","nutrition_info","meal_suggestion","book_flight"}
  def rows(split):return [(i,t,"device_support" if l in pos else "out_of_scope") for i,(t,l) in enumerate(d[split]) if l in pos|neg]
  train,test=rows("train"),rows("test")
  base=lambda t:"device_support" if engine.assess(t,"viewer")["status"]=="answered" else "out_of_scope"
 pipe=make_pipeline(FeatureUnion([("word",TfidfVectorizer(ngram_range=(1,2),min_df=2,sublinear_tf=True)),("char",TfidfVectorizer(analyzer="char_wb",ngram_range=(3,5),min_df=2,sublinear_tf=True))]),LogisticRegression(C=1.0,class_weight="balanced",max_iter=1000,random_state=42))
 pipe.fit([t for _,t,_ in train],[y for _,_,y in train]);gold=[y for _,_,y in test];pred=pipe.predict([t for _,t,_ in test]).tolist();baseline=[base(t) for _,t,_ in test]
 def metrics(p):return {"accuracy":accuracy_score(gold,p),"macro_f1":f1_score(gold,p,average="macro"),"classes":classification_report(gold,p,output_dict=True,zero_division=0),"confusion_matrix":confusion_matrix(gold,p,labels=sorted(set(gold))).tolist()}
 out={"task":a.task,"source":"same pinned dataset as pilot","sklearn":sklearn_version,"train":len(train),"test":len(test),"split":"normalized exact-text group holdout, seed=42" if a.task=="flowdesk" else "CLINC official train/test, 12 specified intent classes","baseline":metrics(baseline),"tfidf_logreg":metrics(pred),"rows":[{"id":int(i),"input_sha256":hashlib.sha256(t.encode()).hexdigest(),"gold":y,"baseline":b,"pred":v} for (i,t,y),b,v in zip(test,baseline,pred)]}
 Path(a.output).write_text(json.dumps(out,indent=2)+"\n")
 print(a.task,"train",len(train),"test",len(test),"baseline",out["baseline"]["accuracy"],"ML",out["tfidf_logreg"]["accuracy"],"F1",out["tfidf_logreg"]["macro_f1"])
if __name__=="__main__":
 p=argparse.ArgumentParser();p.add_argument("task",choices=["flowdesk","ops"]);p.add_argument("--source",required=True);p.add_argument("--root",default="..");p.add_argument("--output",required=True);main(p.parse_args())
