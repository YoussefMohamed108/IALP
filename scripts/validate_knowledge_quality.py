"""Live MiniLM/Chroma integration check in an isolated temporary vector store."""
import json
import os
from pathlib import Path
import sys
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
work=ROOT / "tmp" / ("knowledge-quality-"+uuid.uuid4().hex)
os.environ["IALP_VECTOR_STORE_DIR"]=str(work)
os.environ["IALP_KNOWLEDGE_DEVICE"]="cpu"


def main():
    from ai_services import knowledge_service as service
    records=[{"id":1,"document_id":1,"document_name":"camera.txt","text":"Intrinsic camera parameters map camera coordinates into image coordinates and model focal length."},
             {"id":2,"document_id":2,"document_name":"unrelated.txt","text":"Photosynthesis converts sunlight into stored chemical energy in plants."}]
    service.ingest(service.IngestRequest(course_id=1,chunks=records))
    service.ingest(service.IngestRequest(course_id=2,chunks=[{**records[1],"id":3}]))
    query=service.SearchRequest(course_id=1,query="intrinsic camera parameters focal length",limit=1)
    result=service.search(query)
    assert result["items"][0]["chunk_id"]==1
    other=service.search(service.SearchRequest(course_id=2,query=query.query))
    assert all(item["chunk_id"]==3 for item in other["items"])
    service.delete_document(1,1)
    assert 1 not in service.lexical_cache
    after=service.search(query)
    assert all(item["chunk_id"]!=1 for item in after["items"])
    service.ingest(service.IngestRequest(course_id=1,chunks=[{**records[0],"id":4}]))
    assert 1 not in service.lexical_cache
    assert service.search(query)["items"][0]["chunk_id"]==4
    report={"hybrid_search":True,"course_isolation":True,"delete_invalidation":True,"upsert_invalidation":True,
            "store":str(work),"model_version":result["model_version"]}
    (ROOT/"data/evaluations/knowledge-integration-20261013.json").write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    main()
