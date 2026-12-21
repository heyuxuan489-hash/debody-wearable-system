#include <SPI.h>
#include <MFRC522.h>
// Assumes RC522 SPI reader. Change pins if your wiring differs.
const byte SS_PIN=10, RST_PIN=9, BUTTON_PIN=2;
MFRC522 reader(SS_PIN,RST_PIN);
bool stable=HIGH, lastRaw=HIGH;
unsigned long changedAt=0;
void setup(){
  Serial.begin(115200);
  pinMode(BUTTON_PIN,INPUT_PULLUP);
  SPI.begin(); reader.PCD_Init();
  Serial.println(F("READY"));
}
void loop(){
  bool raw=digitalRead(BUTTON_PIN);
  if(raw!=lastRaw){lastRaw=raw;changedAt=millis();}
  if(raw!=stable && millis()-changedAt>=35){stable=raw;if(stable==LOW)Serial.println(F("BUTTON"));}
  if(reader.PICC_IsNewCardPresent() && reader.PICC_ReadCardSerial()){
    Serial.print(F("RFID,"));
    for(byte i=0;i<reader.uid.size;i++){
      if(i)Serial.print(' ');
      if(reader.uid.uidByte[i]<16)Serial.print('0');
      Serial.print(reader.uid.uidByte[i],HEX);
    }
    Serial.println();reader.PICC_HaltA();reader.PCD_StopCrypto1();
  }
}
