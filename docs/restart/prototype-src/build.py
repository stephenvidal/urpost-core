import os
os.chdir(os.path.dirname(os.path.abspath(__file__)))
h=open('a-head.html').read()
js=''.join(open(f).read()+'\n' for f in ['f-theme.js','b-js1.js','c-js2.js','d-js3.js','e-js4.js','g-sched.js','h-remove.js','i-plus.js','j-cadence.js'])+'render();\n'
open('../prototype.html','w').write(h+'<div id="app"></div>\n<script>\n'+js+'</script>\n')
