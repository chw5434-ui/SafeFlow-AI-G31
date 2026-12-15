// G31 educational LED prototype. Not for real traffic signals.
const byte VR=8, VY=9, VG=10, PR=11, PG=12;
char state='R';
unsigned long changed=0, heartbeat=0;
bool timedOut=true;
void show(char s) {
  digitalWrite(VG,LOW); digitalWrite(PG,LOW); // interlock: clear both greens first
  digitalWrite(VR,s=='R'||s=='W'); digitalWrite(VY,s=='Y');
  digitalWrite(PR,s!='W'); digitalWrite(VG,s=='G'); digitalWrite(PG,s=='W');
}
void setState(char s) { if(s!=state){state=s;changed=millis();} show(state); }
void setup(){for(byte p=8;p<=12;p++)pinMode(p,OUTPUT);Serial.begin(9600);changed=millis();show('R');}
void loop(){
  unsigned long now=millis();
  while(Serial.available()){
    char c=Serial.read();
    if(c!='G'&&c!='Y'&&c!='R'&&c!='W') continue;
    heartbeat=millis();
    if(timedOut){if(c=='R'){timedOut=false;state='R';changed=millis();show('R');}continue;}
    if(c==state) continue;
    if(c=='R'){setState('R');continue;}
    if(c=='Y'&&state=='G'){setState('Y');continue;}
    if((c=='W'||c=='G')&&state=='R'&&millis()-changed>=900){setState(c);continue;}
    Serial.println("REJECT transition");
  }
  if(millis()-heartbeat>2000){if(!timedOut){timedOut=true;setState('R');}show('R');digitalWrite(VR,(millis()/500)%2);}
}
