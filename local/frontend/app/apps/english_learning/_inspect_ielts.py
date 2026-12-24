import os, re
p = 'data/_src/ielts/IELTS Word List.txt'
with open(p, encoding='utf-8', errors='ignore') as f:
    lines = [l.rstrip('\n') for l in f]
out = []
for i in range(8, 40):
    if i < len(lines):
        out.append(str(i) + ': ' + repr(lines[i]))
pat = re.compile(r'^[A-Za-z][A-Za-z\x27._-]*\s*[\[\(]')
for i, l in enumerate(lines):
    if pat.match(l):
        out.append('FIRST_ENTRY@' + str(i) + ': ' + repr(l))
        break
open('_inspect2.txt', 'w', encoding='utf-8').write('\n'.join(out))
