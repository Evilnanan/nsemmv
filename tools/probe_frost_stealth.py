"""Trace nearby-frost concealment through native onset, delivery and lifetime.

Explicit actors and collision arrivals drive original hit reception, relation
filters, grants, conditional effects and timers. No running game or geometry.
"""
import argparse,itertools,json,math,struct
from pathlib import Path
from native_effect_runtime import BASE,OBJ,STOP,Chain,Inputs,sha
from native_hit_runtime import HitReceiver, SOURCE
from probe_friede_frost import probe_friede_frost
from probe_weapon_ailments import probe_weapon_ailments
from unicorn.x86_const import *
p=argparse.ArgumentParser(description=__doc__)
for name in ('exe','extracted','output'):p.add_argument(name,type=Path)
p.add_argument('--friede', nargs=3, type=Path, metavar=('ASSETS', 'REINFORCE', 'OUTPUT'))
p.add_argument('--weapon-ailments', nargs=4, type=Path, metavar=('ASSETS', 'REINFORCE', 'TAE', 'OUTPUT'))
a=p.parse_args();x=Inputs(a.exe,a.extracted)
attacks=Inputs.table(a.extracted.with_suffix('.AtkParam_Pc.param').read_bytes(),0x1d0)
bullets=Inputs.table(a.extracted.with_suffix('.Bullet.param').read_bytes(),0x100)
root,marker,leaf=7260702,503,7260703
assert x.x['tables']['AttachEffectParam']['7260700']['passiveSpEffectId_1']==root
assert x.x['tables']['AttachEffectParam']['7260700']['exclusivityId']==800
r=x.spells[str(root)]
assert r['spCategory']==10 and r['effectEndurance']==-1 and r['invocationConditionsStateChange1']==2280 and r['cycleOccurrenceSpEffectId']==leaf
r=x.spells[str(marker)];assert r['stateInfo']==2280 and r['effectEndurance']==0
assert [r[k] for k in ('effectTargetSelfTarget','effectTargetFriendlyTarget','effectTargetOpposeTarget')]==[1,0,1]
r=x.spells[str(leaf)];assert r['spCategory']==20 and r['stateInfo']==600 and r['effectEndurance']==5
assert r['sightSearchEnemyRate']==r['hearingSearchEnemyRate']==1
r=x.spells['502'];assert r['stateInfo']==467 and r['behaviorId']==2101 and r['invocationConditionsStateChange1']==260
behavior=x.x['tables']['BehaviorParam_PC']['2101'];bullet=x.x['tables']['Bullet']['1010'];attack=x.x['tables']['AtkParam_Pc']['2']
assert behavior['refType']==1 and behavior['refId']==1010
assert bullet['atkId_Bullet']==2 and bullet['spEffectId0']==marker and bullet['spEffectId1']==24240
assert bullet['life']==.5 and bullet['hitRadius']==bullet['hitRadiusMax']==7 and bullet['numShoot']==1 and bullet['HitBulletID']==-1
assert [attack[k] for k in ('selfTarget','friendlyTarget','opposeTarget','disableHitSpEffect')]==[1,0,1,0]
class Hit(HitReceiver):
 def __init__(self,kind=4,maximum=500):super().__init__(x,attacks,kind,maximum)
 def hit(self,ids=(503,24240),attack=2,scale=0):super().hit(ids,attack,scale)

class Onset(Hit):
 def __init__(self,maximum):super().__init__(4,maximum);self.shots=[];self.frame=0
 def hook(self,u,address,size,user):
  pc=address-BASE
  def ret(v=0):
   u.reg_write(UC_X86_REG_RAX,v);sp=u.reg_read(UC_X86_REG_RSP);u.reg_write(UC_X86_REG_RIP,struct.unpack('<Q',u.mem_read(sp,8))[0]);u.reg_write(UC_X86_REG_RSP,sp+8)
  if pc in(0x3ced90,0x4d1b20):
   self.stubs.add('3CED90/4D1B20 explicit frozen actor context');ret(OBJ+0xd000 if pc==0x3ced90 else 0)
  elif pc==0x3975d0:
   self.stubs.add('3975D0 Behavior request recorder; original state-467 emission gate')
   self.shots.append(dict(frame=self.frame,behavior=u.reg_read(UC_X86_REG_RDX),payload=bytes(u.mem_read(u.reg_read(UC_X86_REG_R9),8)).hex()));ret(1)
  else:super().hook(u,address,size,user)
class Projectile(Chain):
 def __init__(self):super().__init__(x);self.frame=0;self.shots=[]
 def hook(self,u,address,size,user):
  def ret(v=0):
   u.reg_write(UC_X86_REG_RAX,v);sp=u.reg_read(UC_X86_REG_RSP);u.reg_write(UC_X86_REG_RIP,struct.unpack('<Q',u.mem_read(sp,8))[0]);u.reg_write(UC_X86_REG_RSP,sp+8)
  pc=address-BASE
  if pc==0xe87800:
   assert u.reg_read(UC_X86_REG_RDX)&0xffffffff==1010
   self.stubs.add('E87800 actual frost-notification Bullet lookup')
   u.mem_write(OBJ+0xe900,bullets[1010]);ptr=u.reg_read(UC_X86_REG_RCX)
   u.mem_write(ptr,struct.pack('<QI',OBJ+0xe900,1010));ret(ptr)
  elif pc==0x347700:
   self.stubs.add('347700 projectile recorder; no scene collision');self.shots.append(self.frame);ret(1)
  else:super().hook(u,address,size,user)
checks=dict(onset=[],projectile=[],recipients=[],lifetime=[],repeat=[],sourceVariants=[]);stubs=set()
def record(key,c,**row):checks[key].append(row);stubs.update(c.stubs)
def step(c,fps=60):c.qualify();c.update(1/fps)
def hidden(c):return bool(c.invoke(0x508e20,[OBJ,600])&255)
def leaves(c):return [n for n in c.nodes() if n['id']==leaf and not n['flags']&0x800c0003]
def equip(copies,sourceType=6,same=False):
 c=Hit();c.same=same;c.u.mem_write(SOURCE+0x74,bytes([sourceType]));c.u.mem_write(OBJ+0x6074,b'\1')
 for _ in range(copies):c.grant(root)
 c.qualify();c.update(0)
 return c
for immune,resistance in itertools.product((False,True),(1,49,50,51,100,500)):
 c=Onset(resistance)
 if immune:c.grant(9642)
 c.qualify();c.update(0);c.hit(1501000,700000281)
 for frame in range(60):c.frame=frame;step(c);c.invoke(0x50a8d0,[OBJ])
 expected=not immune and resistance<=50
 assert len(c.shots)==int(expected),(immune,resistance,c.shots,c.nodes())
 if expected:assert c.shots[0]['behavior']==2101 and c.shots[0]['payload']=='dc00000002ff0000'
 record('onset',c,immune=immune,resistance=resistance,triggered=expected,shots=c.shots,nodes=c.nodes())
for fps in (30,60,120):
 c=Projectile();slot=OBJ+0x4000
 c.u.mem_write(slot+0x329,b'\1');c.u.mem_write(slot+0x334,struct.pack('<I',1010));c.u.mem_write(slot+0x494,b'\1')
 for frame in range(fps):c.frame=frame;c.invoke(0x343280,[slot],{UC_X86_REG_XMM1:1/fps})
 assert c.shots==[0];record('projectile',c,fps=fps,shots=c.shots)
# Both recipient and source identity are explicit. No relation predicate or
# eligibility result is stubbed; same-actor and opposing/friendly paths execute.
for copies,(sourceType,same) in itertools.product((0,1,3),[(i,False) for i in range(10)]+[(1,True)]):
 c=equip(copies,sourceType,same);c.hit();markerPresent=any(n['id']==marker for n in c.nodes())
 for _ in range(8):step(c)
 eligible=same or sourceType in (6,7,8,9)
 assert markerPresent==eligible,(copies,sourceType,same,c.nodes())
 assert hidden(c)==bool(copies and eligible)
 assert len(leaves(c))==int(bool(copies and eligible))
 record('recipients',c,copies=copies,sourceType=sourceType,same=same,eligible=eligible,markerPresent=markerPresent,hidden=hidden(c),nodes=c.nodes())
for fps,copies,same in itertools.product((30,60,120),(0,1,3),(False,True)):
 c=equip(copies,same=same);c.hit();first=None;last=None
 for frame in range(7*fps):
  step(c,fps)
  if hidden(c):
   first=frame if first is None else first;last=frame;assert len(leaves(c))==1
 assert bool(first is not None)==bool(copies)
 if copies:assert abs((last-first+1)/fps-5)<=3.01/fps
 assert not hidden(c) and not leaves(c)
 record('lifetime',c,fps=fps,copies=copies,same=same,first=first,last=last,remaining=c.nodes())
for copies,same,starts in itertools.product((1,3),(False,True),([0],[0,1],[0,3],[0,6])):
 c=equip(copies,same=same);transitions=[];previous=False;lifetimes=[]
 for frame in range((starts[-1]+7)*60):
  if frame in [start*60 for start in starts]:c.hit()
  step(c);now=hidden(c)
  if now!=previous:transitions.append(dict(frame=frame,hidden=now));previous=now
  if frame in [start*60+8 for start in starts]:
   assert len(leaves(c))==1 and 4.8<leaves(c)[0]['lifetime']<=5
   lifetimes.append(dict(frame=frame,lifetime=leaves(c)[0]['lifetime']))
 assert not hidden(c) and abs(transitions[-1]['frame']/60-(starts[-1]+5))<.1
 record('repeat',c,copies=copies,same=same,starts=starts,transitions=transitions,lifetimes=lifetimes)
# Some candidate rows omit the notification cycle. Record the actual full hit
# path, but do not infer their current availability or promise every frost source.
for id in (1501000,107500,107504,1692100,1702000,20000874):
 c=Onset(1);c.hit(id,700000281,scale=1)
 for frame in range(60):c.frame=frame;step(c);c.invoke(0x50a8d0,[OBJ])
 expected=x.spells[str(id)]['cycleOccurrenceSpEffectId']==502
 assert any(n['id']==id for n in c.nodes()) and len(c.shots)==int(expected),(id,c.shots,c.nodes())
 record('sourceVariants',c,effect=id,cycle=x.spells[str(id)]['cycleOccurrenceSpEffectId'],shots=c.shots,nodes=c.nodes())
output=dict(schema=1,exeSha256=sha(x.raw),regulationSha256=x.x['hashes']['regulation.bin'],paramSha256=sha(x.param),
 effect=7260700,root=root,marker=marker,leaf=leaf,behavior=behavior,bullet=bullet,attack=attack,
 rows={str(id):x.spells[str(id)] for id in (root,marker,leaf,502,24240,24245,1501000)},checks=checks,
 native=dict(hit='43BE60',grant='3C80A0 / 3C7FD0',onset='42D110',emission='50A8D0 → 397570 → 3975D0',
 projectile='343280 → 347700',relation='52CC60 → 3D1B30',insert='50D060',qualify='5057D0',update='50ACD0',state='508E20 (AL)'),
 stubs=sorted(stubs|{'explicit neutral hit metadata, Bullet payload delivery and relation identities; no geometry, collision construction or network delivery',
 'state-600 query only; final AI/render behavior, full actions and interruption cleanup not simulated',
 'source variants use explicit status correction 1 to compare their notification cycles, not a claim about the ghostflame attack inheriting these rows; availability and alternate paths remain unverified'}),gameplayVerified=False)
a.output.write_text(json.dumps(output,ensure_ascii=False,indent=2)+'\n')
print('PASS', {k:len(v) for k,v in checks.items()}, 'nearby-frost concealment cases')
if a.friede:
 probe_friede_frost(x, *a.friede, Hit, Onset)
if a.weapon_ailments:
 probe_weapon_ailments(x, a.extracted, *a.weapon_ailments, Hit, Onset)
