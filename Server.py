import os, subprocess, threading, uuid
from pathlib import Path
from flask import Flask, jsonify, request, send_file, send_from_directory
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

UPLOAD_FOLDER = "uploads"
OUTPUT_FOLDER = "outputs"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(OUTPUT_FOLDER, exist_ok=True)

jobs = {}

def compress_video(job_id, input_path, output_path, crf, preset, scale, codec):
    try:
        jobs[job_id]["status"] = "compressing"
        jobs[job_id]["message"] = "Starting..."
        codec_map = {"h264":"libx264","h265":"libx265","vp9":"libvpx-vp9"}
        cmd = ["ffmpeg","-y","-i",input_path,"-c:v",codec_map.get(codec,"libx264"),"-crf",str(crf),"-c:a","aac","-b:a","128k","-movflags","+faststart","-progress","pipe:1","-nostats"]
        if codec != "vp9": cmd += ["-preset", preset]
        else: cmd += ["-b:v","0"]
        if scale and scale != "original":
            scale_map = {"1080p":"1920:-2","720p":"1280:-2","480p":"854:-2","360p":"640:-2"}
            cmd += ["-vf", f"scale={scale_map[scale]}"]
        cmd.append(output_path)
        probe = subprocess.run(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",input_path],capture_output=True,text=True)
        duration = float(probe.stdout.strip() or 0)
        process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for line in process.stdout:
            line = line.strip()
            if line.startswith("out_time_ms="):
                try:
                    ms = int(line.split("=")[1])
                    t = ms / 1_000_000
                    if duration > 0:
                        pct = min(99, int((t/duration)*100))
                        jobs[job_id]["progress"] = pct
                        jobs[job_id]["message"] = f"Compressing... {pct}%"
                except: pass
        process.wait()
        if process.returncode != 0:
            jobs[job_id]["status"] = "error"
            jobs[job_id]["message"] = "FFmpeg failed."
            return
        i_size = os.path.getsize(input_path)
        o_size = os.path.getsize(output_path)
        saved = round((i_size-o_size)/i_size*100, 1)
        jobs[job_id].update({"status":"done","progress":100,"message":f"Done! Saved {saved}%","output_path":output_path,"input_size":i_size,"output_size":o_size,"saved_pct":saved,"filename":Path(output_path).name})
    except Exception as e:
        jobs[job_id]["status"] = "error"
        jobs[job_id]["message"] = str(e)
    finally:
        try: os.remove(input_path)
        except: pass

@app.route("/")
def index():
    return send_from_directory(".", "index.html")

@app.route("/compress", methods=["POST"])
def compress():
    if "video" not in request.files: return jsonify({"error":"No file"}), 400
    file = request.files["video"]
    crf = int(request.form.get("crf", 23))
    preset = request.form.get("preset","medium")
    scale = request.form.get("scale","original")
    codec = request.form.get("codec","h264")
    job_id = str(uuid.uuid4())
    ext = Path(file.filename).suffix or ".mp4"
    in_path = os.path.join(UPLOAD_FOLDER, f"{job_id}_input{ext}")
    out_path = os.path.join(OUTPUT_FOLDER, f"{job_id}_compressed{ext}")
    file.save(in_path)
    jobs[job_id] = {"status":"queued","progress":0,"message":"Queued..."}
    t = threading.Thread(target=compress_video, args=(job_id,in_path,out_path,crf,preset,scale,codec))
    t.daemon = True
    t.start()
    return jsonify({"job_id": job_id})

@app.route("/status/<job_id>")
def status(job_id):
    job = jobs.get(job_id)
    if not job: return jsonify({"error":"Not found"}), 404
    return jsonify(job)

@app.route("/download/<job_id>")
def download(job_id):
    job = jobs.get(job_id)
    if not job or job["status"] != "done": return jsonify({"error":"Not ready"}), 404
    return send_file(job["output_path"], as_attachment=True, download_name=job["filename"])

if __name__ == "__main__":
    print("\n Video Compressor — open http://localhost:5000\n")
    app.run(debug=False, port=5000)
