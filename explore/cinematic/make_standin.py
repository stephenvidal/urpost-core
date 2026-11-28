"""Stand-in recording: speaks a short Bible-study script with espeak-ng and writes a transcript.json in the same shape the
transcripts add-on writes (segments with start/end/text, no word timings). Only for the proof of concept, no real recording needed."""
import json, subprocess, sys, wave, tempfile, pathlib
OUT = pathlib.Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
LINES = [
 "Welcome to Bible study tonight. Please open your Bibles to John chapter one, verses one through five.",
 "Listen to how it begins. Before anything was made, before the first morning, the Word was already there.",
 "Now the same truth shows up in the Psalms. Turn with me to Psalm one hundred nineteen, verse one hundred five.",
 "When the night feels long, God does not give us the whole road. He gives us light for the next step.",
 "And Jesus said it plainly, in John 8:12. That is the promise we carry out of this room tonight. Let us pray.",
]
segs, t, wavs = [], 0.0, []
for i, line in enumerate(LINES):
    w = OUT / f"l{i}.wav"
    subprocess.run(["espeak-ng", "-v", "en-us+f3", "-s", "150", "-p", "40", "-w", str(w), line], check=True)
    with wave.open(str(w)) as f: d = f.getnframes() / f.getframerate()
    segs.append({"start": round(t + 0.4, 2), "end": round(t + 0.4 + d, 2), "text": line}); t += d + 1.6; wavs.append((w, 0.4)); 
# concat with silence between
lst = OUT / "list.txt"; sil = OUT / "sil.wav"
subprocess.run(["ffmpeg","-y","-v","error","-f","lavfi","-i","anullsrc=r=22050:cl=mono","-t","1.6","-ar","22050",str(sil)],check=True)
pre = OUT / "pre.wav"; subprocess.run(["ffmpeg","-y","-v","error","-f","lavfi","-i","anullsrc=r=22050:cl=mono","-t","0.4",str(pre)],check=True)
lst.write_text("file pre.wav\n" + "".join(f"file {w.name}\nfile sil.wav\n" for w, _ in wavs))
subprocess.run(["ffmpeg","-y","-v","error","-f","concat","-safe","0","-i",str(lst),"-ar","44100","-ac","2","-af","highpass=f=80,acompressor,volume=1.5",str(OUT/"service.m4a")],check=True)
(OUT/"transcript.json").write_text(json.dumps({"language":"en","segments":segs},indent=1))
print(json.dumps(segs,indent=1)); print("total", t)
