import sys,statistics as st
pace=None; landed=None; out={}
for line in sys.stdin:
    p=line.split()
    if len(p)<3: continue
    if p[1]=="PACE": pace=p[2]; landed=None
    elif p[1:3]==["SITE","landed"]: landed=float(p[0])
    elif p[1:3]==["SITE","move"] and landed and pace: out.setdefault(pace,[]).append(float(p[0])-landed); landed=None
for k,v in out.items(): print("SPEED",k,"s: median %.2f, from %.2f to %.2f, %d moves"%(st.median(v),min(v),max(v),len(v)))
