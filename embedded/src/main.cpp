
#include <Arduino.h>
#include <WiFi.h>
#include <PubSubClient.h>
#ifdef WOKWI_SIMULATION
#include <DHTesp.h>
#include <esp_arduino_version.h>
#endif

#include "secrets.h"
#ifdef WOKWI_SIMULATION
const char* MQTT_SERVER = "host.wokwi.internal";
const char* MQTT_CLIENT_ID = "ESP32_SmartHome_Wokwi";
#else
const char* MQTT_SERVER = MQTT_PHYSICAL_HOST;
const char* MQTT_CLIENT_ID = "ESP32_SmartHome";
#endif

const int LED_PIN = 2;
bool lightOn = false;

#ifdef WOKWI_SIMULATION
const int FAN_LED_PIN = 25;
bool fanOn = false;
const int DOOR_SERVO_PIN = 18;
#if ESP_ARDUINO_VERSION_MAJOR < 3
const int DOOR_SERVO_CHANNEL = 0;
#endif
const int SERVO_HZ = 50;
const int SERVO_BITS = 14;
const unsigned int CLOSED_DUTY = 600UL * (1UL << SERVO_BITS) / 20000UL;
const unsigned int OPEN_DUTY = 1500UL * (1UL << SERVO_BITS) / 20000UL;
bool doorServoReady = false;
const char* doorState = nullptr;
const int DHT_PIN = 26;
const int PIR_PIN = 27;
const unsigned long DHT_INTERVAL_MS = 5000;
DHTesp dht;
unsigned long lastDhtRead = 0;
int lastMotion = -1;
int lastPublishedMotion = -1;
#endif

WiFiClient wifiClient;
PubSubClient mqtt(wifiClient);

const char* powerState(bool on) {
  return on ? "ON" : "OFF";
}

void reportCommandState(const char* topic, const char* state) {
  // Retain the latest state for new subscribers. Only the live reply confirms a command.
  mqtt.publish(topic, state, true);
  mqtt.publish(topic, state);
}

#ifdef WOKWI_SIMULATION
bool writeDoorServo(unsigned int duty) {
  if (!doorServoReady) {
    return false;
  }
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  return ledcWrite(DOOR_SERVO_PIN, duty);
#else
  ledcWrite(DOOR_SERVO_CHANNEL, duty);
  return true;
#endif
}

void monitorSensors(unsigned long now) {
  const int motion = digitalRead(PIR_PIN);
  const char* motionState = motion == HIGH ? "DETECTED" : "CLEAR";
  if (motion != lastMotion) {
    Serial.printf("Motion: %s\n", motionState);
    lastMotion = motion;
  }
  if (motion != lastPublishedMotion && mqtt.connected() &&
      mqtt.publish("home/sensors/motion", motionState, true)) {
    lastPublishedMotion = motion;
  }

  if (now - lastDhtRead < DHT_INTERVAL_MS) {
    return;
  }
  lastDhtRead = now;
  const TempAndHumidity reading = dht.getTempAndHumidity();
  if (!isfinite(reading.temperature) || !isfinite(reading.humidity)) {
    Serial.printf("DHT22 read failed: %s\n", dht.getStatusString());
    return;
  }

  char temperature[16];
  char humidity[16];
  snprintf(temperature, sizeof(temperature), "%.1f", reading.temperature);
  snprintf(humidity, sizeof(humidity), "%.1f", reading.humidity);
  Serial.printf("Temperature: %s C | Humidity: %s %%\n", temperature, humidity);
  if (mqtt.connected()) {
    mqtt.publish("home/sensors/temperature", temperature, true);
    mqtt.publish("home/sensors/humidity", humidity, true);
  }
}
#endif

void onMessage(char* topic, byte* payload, unsigned int length) {
  String message;

  for (unsigned int i = 0; i < length; i++) {
    message += (char)payload[i];
  }

  Serial.println("Received: " + message);

  if (String(topic) == "home/light/set" && (message == "ON" || message == "OFF")) {
    lightOn = message == "ON";
    digitalWrite(LED_PIN, lightOn ? HIGH : LOW);
    reportCommandState("home/light/state", powerState(lightOn));
  }
#ifdef WOKWI_SIMULATION
  else if (String(topic) == "home/fan/set" && (message == "ON" || message == "OFF")) {
    fanOn = message == "ON";
    digitalWrite(FAN_LED_PIN, fanOn ? HIGH : LOW);
    reportCommandState("home/fan/state", powerState(fanOn));
  }
  else if (String(topic) == "home/door/set" && (message == "OPEN" || message == "CLOSE")) {
    const bool open = message == "OPEN";
    if (writeDoorServo(open ? OPEN_DUTY : CLOSED_DUTY)) {
      doorState = open ? "OPEN" : "CLOSED";
      reportCommandState("home/door/state", doorState);
    } else {
      Serial.println("Door servo PWM unavailable");
    }
  }
#endif
}

void setup() {
  Serial.begin(115200);
  pinMode(LED_PIN, OUTPUT);
  digitalWrite(LED_PIN, LOW);

#ifdef WOKWI_SIMULATION
  pinMode(FAN_LED_PIN, OUTPUT);
  digitalWrite(FAN_LED_PIN, LOW);
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  doorServoReady = ledcAttach(DOOR_SERVO_PIN, SERVO_HZ, SERVO_BITS);
#else
  doorServoReady = ledcSetup(DOOR_SERVO_CHANNEL, SERVO_HZ, SERVO_BITS) > 0;
  if (doorServoReady) {
    ledcAttachPin(DOOR_SERVO_PIN, DOOR_SERVO_CHANNEL);
  }
#endif
  if (writeDoorServo(CLOSED_DUTY)) {
    doorState = "CLOSED";
  }
  pinMode(PIR_PIN, INPUT);
  dht.setup(DHT_PIN, DHTesp::DHT22);
  WiFi.begin("Wokwi-GUEST", "", 6);
#else
  WiFi.begin(WIFI_SSID, WIFI_PASS);
#endif

  Serial.print("Connecting WiFi");
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }

  Serial.println("\nWiFi connected!");
  Serial.println(WiFi.localIP());

  mqtt.setServer(MQTT_SERVER, 1883);
  mqtt.setCallback(onMessage);
}

void loop() {
  const unsigned long now = millis();
  const unsigned long reconnectInterval = 2000;
  static unsigned long lastConnectAttempt = now - reconnectInterval;
  if (!mqtt.connected() && now - lastConnectAttempt >= reconnectInterval) {
    lastConnectAttempt = now;
    if (mqtt.connect(MQTT_CLIENT_ID, MQTT_USER, MQTT_PASS)) {
      Serial.println("MQTT connected!");
      mqtt.subscribe("home/light/set");
      mqtt.publish("home/light/state", powerState(lightOn), true);
#ifdef WOKWI_SIMULATION
      mqtt.subscribe("home/fan/set");
      mqtt.subscribe("home/door/set");
      mqtt.publish("home/fan/state", powerState(fanOn), true);
      // Clear any retained door state if the servo did not initialize.
      mqtt.publish("home/door/state", doorState ? doorState : "", true);
      lastPublishedMotion = -1;
#endif
    } else {
      Serial.print("MQTT failed, state: ");
      Serial.println(mqtt.state());
    }
  }

  mqtt.loop();
#ifdef WOKWI_SIMULATION
  monitorSensors(now);
#endif
}
