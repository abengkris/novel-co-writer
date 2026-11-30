import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse

def hasil(nama):
    return {
        "stage": "STAGE_SUCCESS",
        "prediction_short": "AI",
        "fraction_ai": 0.72,
        "fraction_ai_assisted": 0.18,
        "fraction_human": 0.10,
        "num_ai_segments": 2,
        "num_ai_assisted_segments": 1,
        "num_human_segments": 1,
        "version": "4.1",
        "windows": [
            {"text": f"{nama}: kalimat yang ditandai AI.", "label": "AI-Generated",
             "confidence": "High", "ai_assistance_score": 0.91},
            {"text": "Kalimat manusia.", "label": "Human Written",
             "confidence": "High", "ai_assistance_score": 0.03},
        ],
    }

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def kirim(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        p = urlparse(self.path).path
        if p == "/models":
            self.kirim({"models": ["default", "pangram-4"]})
        elif p.startswith("/task/"):
            self.kirim(hasil("task"))
        elif p == "/bulk/b1":
            self.kirim({"bulk_id": "b1", "status": "succeeded", "total_items": 18,
                        "accepted": 18, "succeeded": 18, "failed": 0})
        elif p == "/bulk/b1/results":
            items = [{"index": i, "id": f"bab-{i+1:02d}", "task_id": f"t{i}",
                      "stage": "STAGE_SUCCESS", "result": hasil(f"bab-{i+1:02d}")}
                     for i in range(18)]
            self.kirim({"bulk_id": "b1", "total_items": 18, "items": items, "failed_items": []})
        else:
            self.kirim({"error": "not found"}, 404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        self.rfile.read(n)
        if self.path == "/task":
            self.kirim({"task_id": "t1"})
        elif self.path == "/bulk":
            self.kirim({"bulk_id": "b1", "status": "queued", "total_items": 18,
                        "accepted_items": [], "failed_items": []})
        else:
            self.kirim({"error": "not found"}, 404)

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    server = HTTPServer(("127.0.0.1", port), H)
    print(server.server_address[1], flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
