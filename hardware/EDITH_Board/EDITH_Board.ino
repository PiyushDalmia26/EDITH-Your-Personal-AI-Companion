/*
  EDITH Board: lets EDITH switch lights and relays, set brightness, move servos and read sensors.

  Works on: Arduino Uno, Nano, Mega (USB cable) and ESP32 / ESP8266 / NodeMCU (USB cable or Wi-Fi).

  How to use:
    1. In EDITH, open Hardware and click "Download board code". (EDITH puts your private key in for you.)
    2. Open this file in the Arduino IDE, pick your board and port, and click Upload.
    3. USB: leave WIFI_NAME empty and keep the board plugged in.
       Wi-Fi (ESP only): fill in WIFI_NAME and WIFI_PASSWORD below. After uploading, open the Serial Monitor
       at 115200 baud: it shows the board's address (like 192.168.1.50). Type that into EDITH.

  Commands (one per line, from EDITH):
    PING  |  D <pin> <0|1>  |  P <pin> <0-255>  |  S <pin> <0-180>  |  A <pin>
    T <pin> (LM35)  |  DHT <pin> <11|22>  |  US <trig pin> <echo pin>
  Replies: OK ... | VAL ... | ERR ...
*/

// ============================== Your settings ==============================
const char* WIFI_NAME     = "";               // ESP32/ESP8266 only. Leave "" to use the USB cable.
const char* WIFI_PASSWORD = "";
const char* EDITH_KEY     = "CHANGE-ME-KEY";  // EDITH fills this in when you download the code from it.

#define USE_SERVO 1   // 1 = servo support. On ESP32, first install the "ESP32Servo" library (Library Manager).
#define USE_DHT   0   // 1 = DHT11/DHT22 support. First install "DHT sensor library" by Adafruit (Library Manager).
// ===========================================================================

#if defined(ESP32)
  #include <WiFi.h>
  #include <WebServer.h>
  #include <ESPmDNS.h>
  #define BOARD_NAME "ESP32"
  #define HAS_WIFI 1
  #define ANALOG_MAX 4095
  WebServer server(80);
#elif defined(ESP8266)
  #include <ESP8266WiFi.h>
  #include <ESP8266WebServer.h>
  #include <ESP8266mDNS.h>
  #define BOARD_NAME "ESP8266"
  #define HAS_WIFI 1
  #define ANALOG_MAX 1023
  ESP8266WebServer server(80);
#else
  #if defined(ARDUINO_AVR_UNO)
    #define BOARD_NAME "UNO"
  #elif defined(ARDUINO_AVR_NANO)
    #define BOARD_NAME "NANO"
  #elif defined(ARDUINO_AVR_MEGA2560)
    #define BOARD_NAME "MEGA"
  #else
    #define BOARD_NAME "AVR"
  #endif
  #define HAS_WIFI 0
  #define ANALOG_MAX 1023
#endif

#if USE_SERVO
  #if defined(ESP32)
    #include <ESP32Servo.h>
  #else
    #include <Servo.h>
  #endif
  #define EDITH_SERVOS 4
  Servo servos[EDITH_SERVOS];
  int servoPins[EDITH_SERVOS] = {-1, -1, -1, -1};
#endif

#if USE_DHT
  #include <DHT.h>
  #define MAX_DHT 2
  DHT* dhts[MAX_DHT] = {nullptr, nullptr};
  int dhtPins[MAX_DHT] = {-1, -1};
#endif

String inputLine;
bool wifiStarted = false;
bool wifiAnnounced = false;

// ----------------------------------------------------------------- pins

// "13" -> 13, "A0" -> analog pin 0, "D4" -> NodeMCU D4 on ESP8266, "GPIO5" -> 5. Returns -1 if not valid.
int parsePin(String p) {
  p.trim();
  p.toUpperCase();
  if (p.length() == 0) return -1;
  if (p.startsWith("GPIO")) return p.substring(4).toInt();
  if (p.startsWith("A")) {
    int n = p.substring(1).toInt();
#if defined(ESP8266)
    return n == 0 ? A0 : -1;
#elif defined(ESP32)
    return -1;  // on ESP32, use the GPIO number printed on the board (like 34)
#else
    return n < NUM_ANALOG_INPUTS ? A0 + n : -1;
#endif
  }
  if (p.startsWith("D")) {
    int n = p.substring(1).toInt();
#if defined(ESP8266)
    const int d[] = {16, 5, 4, 0, 2, 14, 12, 13, 15, 3, 1};
    return n <= 10 ? d[n] : -1;
#else
    return n;
#endif
  }
  if (!isDigit(p[0])) return -1;
  return p.toInt();
}

// Pins that must never be driven: the USB serial pins, and on ESP32 the flash chip pins.
bool safePin(int pin) {
  if (pin < 0) return false;
#if defined(ESP32)
  if (pin == 1 || pin == 3 || (pin >= 6 && pin <= 11) || pin > 48) return false;
#elif defined(ESP8266)
  if (pin == 1 || pin == 3 || (pin >= 6 && pin <= 11)) return false;
  if (pin > 16 && pin != A0) return false;
#else
  if (pin == 0 || pin == 1 || pin >= NUM_DIGITAL_PINS) return false;
#endif
  return true;
}

String pinError(String raw) {
#if defined(ESP32)
  if (raw.startsWith("A") || raw.startsWith("a")) return "ERR on ESP32 use the GPIO number, like 34";
#endif
  return "ERR pin " + raw + " can't be used";
}

String word_at(String s, int index) {
  s.trim();
  for (int i = 0; i < index; i++) {
    int sp = s.indexOf(' ');
    if (sp < 0) return "";
    s = s.substring(sp + 1);
    s.trim();
  }
  int sp = s.indexOf(' ');
  return sp < 0 ? s : s.substring(0, sp);
}

// ----------------------------------------------------------------- commands

String handle(String line) {
  line.trim();
  if (line.length() == 0) return "ERR empty";
  String cmd = word_at(line, 0);
  cmd.toUpperCase();
  String a1 = word_at(line, 1), a2 = word_at(line, 2);

  if (cmd == "PING") return String("OK EDITH ") + BOARD_NAME;

  int pin = parsePin(a1);
  if (cmd != "US" && !safePin(pin)) return pinError(a1);

  if (cmd == "D") {
    pinMode(pin, OUTPUT);
    digitalWrite(pin, a2.toInt() ? HIGH : LOW);
    return "OK";
  }
  if (cmd == "P") {
    int v = constrain((int)a2.toInt(), 0, 255);
    pinMode(pin, OUTPUT);
    analogWrite(pin, v);
    return "OK";
  }
  if (cmd == "S") {
#if USE_SERVO
    int angle = constrain((int)a2.toInt(), 0, 180);
    int slot = -1;
    for (int i = 0; i < EDITH_SERVOS; i++) if (servoPins[i] == pin) slot = i;
    if (slot < 0) {
      for (int i = 0; i < EDITH_SERVOS; i++) if (servoPins[i] < 0) { slot = i; break; }
      if (slot < 0) return "ERR too many servos (4 max)";
      servos[slot].attach(pin);
      servoPins[slot] = pin;
    }
    servos[slot].write(angle);
    return "OK";
#else
    return "ERR servo support is off (set USE_SERVO 1)";
#endif
  }
  if (cmd == "A") {
    pinMode(pin, INPUT);
    return String("VAL ") + analogRead(pin) + " " + ANALOG_MAX;
  }
  if (cmd == "T") {  // LM35: 10 mV per degree C
    pinMode(pin, INPUT);
#if defined(ESP32)
    float mv = analogReadMilliVolts(pin);
#elif defined(ESP8266)
    float mv = analogRead(pin) * 3300.0 / 1023.0;
#else
    float mv = analogRead(pin) * 5000.0 / 1023.0;
#endif
    return String("VAL ") + String(mv / 10.0, 1);
  }
  if (cmd == "DHT") {
#if USE_DHT
    int slot = -1;
    for (int i = 0; i < MAX_DHT; i++) if (dhtPins[i] == pin) slot = i;
    if (slot < 0) {
      for (int i = 0; i < MAX_DHT; i++) if (dhtPins[i] < 0) { slot = i; break; }
      if (slot < 0) return "ERR too many DHT sensors (2 max)";
      dhts[slot] = new DHT(pin, a2.toInt() == 22 ? DHT22 : DHT11);
      dhts[slot]->begin();
      dhtPins[slot] = pin;
      delay(1200);  // a DHT needs a moment after starting
    }
    float t = dhts[slot]->readTemperature();
    float h = dhts[slot]->readHumidity();
    if (isnan(t) || isnan(h)) return "ERR the DHT sensor isn't answering, check its wiring";
    return String("VAL ") + String(t, 1) + " " + String(h, 0);
#else
    return "ERR DHT support is off (set USE_DHT 1 and install the DHT library)";
#endif
  }
  if (cmd == "US") {  // HC-SR04 ultrasonic: trig pin, echo pin
    int trig = parsePin(a1), echo = parsePin(a2);
    if (!safePin(trig)) return pinError(a1);
    if (!safePin(echo)) return pinError(a2);
    pinMode(trig, OUTPUT);
    pinMode(echo, INPUT);
    digitalWrite(trig, LOW);
    delayMicroseconds(3);
    digitalWrite(trig, HIGH);
    delayMicroseconds(10);
    digitalWrite(trig, LOW);
    unsigned long us = pulseIn(echo, HIGH, 30000UL);  // about 5 m at most
    return String("VAL ") + String(us * 0.0343 / 2.0, 1);
  }
  return "ERR unknown command";
}

// ----------------------------------------------------------------- Wi-Fi (ESP32 / ESP8266)

#if HAS_WIFI
void handleCmd() {
  if (String(EDITH_KEY) == "CHANGE-ME-KEY" || !server.hasArg("key") || server.arg("key") != EDITH_KEY) {
    server.send(403, "text/plain", "ERR wrong key");
    return;
  }
  server.send(200, "text/plain", handle(server.arg("q")));
}

void startWifi() {
  if (strlen(WIFI_NAME) == 0) return;
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_NAME, WIFI_PASSWORD);
  server.on("/cmd", handleCmd);
  server.on("/", []() { server.send(200, "text/plain", "EDITH board"); });
  wifiStarted = true;
}

void checkWifi() {
  if (!wifiStarted) return;
  if (!wifiAnnounced && WiFi.status() == WL_CONNECTED) {
    server.begin();
    MDNS.begin("edith-board");
    MDNS.addService("http", "tcp", 80);
    Serial.print("WIFI ");
    Serial.println(WiFi.localIP());
    Serial.println("Type this address into EDITH > Hardware > Wi-Fi address (or use edith-board.local).");
    if (String(EDITH_KEY) == "CHANGE-ME-KEY")
      Serial.println("Warning: no key yet. Download the board code from EDITH so it can talk to this board.");
    wifiAnnounced = true;
  }
  if (wifiAnnounced) {
    server.handleClient();
#if defined(ESP8266)
    MDNS.update();
#endif
  }
}
#endif

// ----------------------------------------------------------------- setup and loop

void setup() {
  Serial.begin(115200);
#if defined(ESP8266)
  analogWriteRange(255);
#endif
  inputLine.reserve(64);
  delay(50);
  Serial.println(String("READY EDITH ") + BOARD_NAME);
#if HAS_WIFI
  startWifi();
#endif
}

void loop() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      if (inputLine.length()) Serial.println(handle(inputLine));
      inputLine = "";
    } else if (inputLine.length() < 64) {
      inputLine += c;
    }
  }
#if HAS_WIFI
  checkWifi();
#endif
}
