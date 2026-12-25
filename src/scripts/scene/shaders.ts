// All geometry, light and shadow of the block, in GLSL. Comments live out here so they do not ship.
const HEAD = `#version 300 es
precision highp float;precision highp sampler3D;precision highp sampler2DShadow;
`;

// One chamfered cube, 24 vertices worked out from gl_VertexID: 8 corners, each once per face direction. The normals of
// neighbouring faces meet across the chamfer, so edges catch light as if they were rounded. No vertex data to upload.
// at = centre and half width. st = lit, heat, id + how far it is awake with all the others, gone. Id 512 is the shared
// expert: the plate everything stands on.
export const BLOCK_VS = `${HEAD}layout(location=0) in vec4 at;layout(location=1) in vec4 st;
uniform mat4 uVP;uniform vec4 uBase;uniform float uShade;
out vec3 vP,vN;flat out vec4 vA,vS;flat out vec4 vJ;
void main(){
int a=gl_VertexID>>3;vec3 s=vec3(gl_VertexID&1,gl_VertexID>>1&1,gl_VertexID>>2&1)*2.-1.,m=vec3(a==0,a==1,a==2);
float id=floor(st.z);vec3 h=id>511.5?uBase.xyx:vec3(at.w*(1.-uShade*st.w));
vP=at.xyz+s*(h-min(.04,h.y*.3)*(1.-m));vN=s*m;vA=at;vS=vec4(st.xy,id,st.w);
vJ=vec4(fract(sin(id*vec3(12.98,78.23,37.72))*43758.5)-.5,min(fract(st.z)*1.01,1.));
gl_Position=uVP*vec4(vP,1.);}`;

export const SHADE_FS = `${HEAD}void main(){}`;

const BLOCK_IN = `in vec3 vP,vN;flat in vec4 vA,vS;flat in vec4 vJ;out vec4 o;
uniform vec3 uEye;uniform vec4 uL[20],uBase;uniform int uN;uniform mat4 uSM,uV;uniform float uStep,uPaper,uAlpha;
uniform sampler2DShadow uShadow;uniform sampler3D uRoom;
vec3 p,rv;
vec4 room(vec3 q){return texture(uRoom,(q+vec3(6,8,6))/vec3(12,16,12));}
float lamp(vec3 l,float k){return exp(k*(dot(rv,normalize(l-p))-1.));}
`;

// The chamfer (e), a normal with a hair of variation per block, and everything again in camera space: the lamps hang
// from the camera, so the light stays put while the block turns, like an object on a turntable.
const SURFACE = `vec3 a=abs(vN),g=normalize(vN);float e=step(.02,1.-max(a.x,max(a.y,a.z)));
vec3 n=normalize(mix(vN,sign(vN)*step(.02,a),.5*e)+vJ.xyz*.06),v=normalize(uEye-vP),r=reflect(-v,n);
mat3 M=mat3(uV);p=M*vP;rv=M*r;vec3 nv=M*n;
`;

// Key light: one large softbox up on the left, close enough to fall off across the block, with a soft shadow.
const KEY = `vec3 K=vec3(-7,11,7),k=K-p;float kd=219./dot(k,k);k=normalize(k);
vec4 sp=uSM*vec4(vP+g*.06,1.);sp.xyz=sp.xyz*.5+.5;float sh=0.;
for(int i=0;i<16;i++)sh+=texture(uShadow,vec3(sp.xy+(vec2(i&3,i>>2)-1.5)*.002,sp.z));sh/=16.;
float dif=max(dot(nv,k),0.)*sh,lit=vS.x,heat=vS.y;
`;

// Occlusion and bounced light. The lattice is also a tiny volume texture (rgb = lit, heat, dense; a = how much a cell
// blocks), read a little way out from the surface.
const BOUNCE = `vec3 q=vP/uStep,t=abs(g.y)>.7?vec3(1,0,0):vec3(0,1,0),b=normalize(cross(g,t));t=cross(b,g);
vec4 gi=room(q+g*.75)*.5+(room(q+g*.7+t*.8)+room(q+g*.7-t*.8)+room(q+g*.7+b*.8)+room(q+g*.7-b*.8))*.1+room(q+g*1.8)*.15;
float ao=clamp(1.-gi.a,0.,1.);ao*=ao;
`;

// The ten light what stands around them: el is their diffuse light, es their reflection. eb is the glow of the plate.
const TEN = `float el=0.,es=0.;
for(int i=0;i<uN;i++){vec3 l=uL[i].xyz-vP;float d=dot(l,l),c=dot(r,l);el+=uL[i].w*max(dot(n,l),0.)/pow(d+.1,1.5)*exp(-.2*d);es+=uL[i].w*exp(-(d-c*c)*3.5)*step(0.,c)/(1.+d*.4);}
float eb=exp(-2.2*(vP.y-uBase.z))*(1.-max(g.y,0.));
`;

// What the satin faces reflect: a softbox behind, the key, a card on the left and strips at the back that lift the dark
// side off the ground.
const STUDIO = `float bx=p.x-rv.x*(14.+p.z)/min(rv.z,-.05),box=smoothstep(3.5,-3.5,bx+1.)*smoothstep(.1,.5,rv.y)*smoothstep(0.,.4,-rv.z);
float env=.85*box+.7*sh*lamp(K,14.)+.4*lamp(vec3(-13,-3,4),8.)+.35*lamp(vec3(-15,-1,-6),10.)+.5*lamp(vec3(17,-2,-9),12.)+.12*lamp(vec3(15,-4,5),8.)+.03;
float F=mix(.05,.38,e)*(1.+1.5*pow(1.-max(dot(n,v),0.),4.)),spec=env*ao*F*(1.+vJ.y*.5);
`;

// A lit block glows from its middle: brightest where the line of sight passes closest to its heart.
const CORE = `vec3 hc=vA.xyz-vP;float hv=dot(hc,v),core=exp(-1.1*(dot(hc,hc)-hv*hv)/(vA.w*vA.w+1e-4)),form=.82+.18*max(dot(nv,k),0.);
`;

// Colours are linear. Graphite plus light on the dark ground; on paper the same blocks in pale metal, the trace burnt in.
const PAINT = `vec3 HOT=vec3(1.,.145,.0098),INK=vec3(.83,.85,.80);
vec3 c=vec3(.94,1.,.96)*(.016*(1.+vJ.x*.5)*(dif*min(kd,2.2)+ao*.14)+spec)+HOT*(el*.2+es*F*3.+gi.g*.03)+INK*eb*.05;
c+=HOT*heat*core*core*.5*(1.-lit);
c=mix(c,INK*((.55+.6*core)*form*mix(.4,1.,ao))+e*.1+spec,vJ.w);
c=mix(c,mix(vec3(.62,.05,.002),vec3(1.,.235,.032),pow(core,.7))*form+e*vec3(.12,.07,.03)+spec*.8,lit);
float hot=max(lit,smoothstep(0.,.3,heat));
vec3 P=mix(vec3(.86,.85,.79),vec3(.78,.066,.001)*(1.1-.3*heat),hot)*(1.+vJ.x*.06)*(.46*mix(.3,1.,ao)+.6*dif*min(kd,1.15))+vec3(1.,.22,.05)*gi.g*.05*(1.-hot)+e*spec*.5;
c=mix(c,P,uPaper);
if(vS.z>511.5)c=mix(c,mix(INK,vec3(.007,.0075,.0097),uPaper),clamp(.5+(max(abs(vP.x),abs(vP.z))-uBase.x+uBase.w)/(fwidth(vP.x+vP.z)+1e-5),0.,1.));
`;

// A trace of noise keeps the dark gradients from banding. Alpha is premultiplied.
const OUT = `float grain=fract(sin(dot(gl_FragCoord.xy,vec2(12.9898,78.233)))*43758.5453)-.5;
o=vec4(pow(c,vec3(1./2.2))+grain/200.,1.)*uAlpha*(1.-vS.w);`;

export const BLOCK_FS = `${HEAD}${BLOCK_IN}void main(){
${SURFACE}${KEY}${BOUNCE}${TEN}${STUDIO}${CORE}${PAINT}${OUT}}`;

// The paper under the block in the closing section: a contact shadow and the long soft shadow of the key.
export const PAPER_VS = `${HEAD}uniform mat4 uVP;uniform vec4 uBase;out vec2 vQ;
void main(){vQ=(vec2(gl_VertexID&1,gl_VertexID>>1)*2.-1.)*40.;gl_Position=uVP*vec4(vQ.x,uBase.z-uBase.y,vQ.y,1.);}`;
export const PAPER_FS = `${HEAD}in vec2 vQ;uniform vec2 uSun;uniform vec4 uBase;uniform float uAlpha;out vec4 o;
float foot(vec2 q){vec2 d=abs(q)-uBase.x;return length(max(d,0.))+min(max(d.x,d.y),0.);}
void main(){float t=clamp(dot(vQ,uSun)/dot(uSun,uSun),0.,1.),w=.4+2.6*t;
o=vec4(.05,.047,.035,1)*uAlpha*(.34*exp(-1.2*max(foot(vQ),0.))+.24*smoothstep(w,-w,foot(vQ-uSun*t))*(1.-.4*t));}`;
