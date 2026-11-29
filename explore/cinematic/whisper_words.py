"""Word-timed transcript with faster-whisper: python3 whisper_words.py audio model out.json. Audio is decoded by ffmpeg, not PyAV, because faster-whisper 1.x passes metadata_errors= to av.open, which some PyAV versions refuse (the same error the church PC hit on Oct 7)."""
import json, sys, time
from faster_whisper import WhisperModel
t0=time.time(); m=WhisperModel(sys.argv[2], device="cpu", compute_type="int8", cpu_threads=4)
import subprocess, numpy as np
aud=np.frombuffer(subprocess.run(["ffmpeg","-v","error","-i",sys.argv[1],"-ac","1","-ar","16000","-f","f32le","-"],capture_output=True,check=True).stdout,np.float32)
segs, info = m.transcribe(aud, vad_filter=True, word_timestamps=True, language="en")
out=[]
for s in segs:
    out.append({"start":round(s.start,2),"end":round(s.end,2),"text":s.text.strip(),"words":[{"w":w.word.strip(),"start":round(w.start,2),"end":round(w.end,2)} for w in s.words]})
json.dump({"language":info.language,"segments":out},open(sys.argv[3],"w"),indent=1)
print("secs",round(time.time()-t0,1)); [print(s["start"],s["end"],s["text"]) for s in out]
