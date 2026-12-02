// ESP32-S3 AIoT demo firmware.
// DHT22 -> MQTT telemetry; backend -> MQTT cmd -> LED/buzzer.
// Requires: PubSubClient, DHT sensor library, ArduinoJson (v7).
// Copy secrets.example.h to secrets.h and fill in WiFi/MQTT settings.

#include <WiFi.h>
#include <PubSubClient.h>
#include <DHT.h>
#include <ArduinoJson.h>
#include "secrets.h"

#define DHT_PIN 4
#define LED_PIN 2
#define BUZZER_PIN 5
#define SAMPLE_MS 10000UL
#define HEARTBEAT_MS 30000UL
#define RECONNECT_MS 5000UL

DHT dht(DHT_PIN, DHT22);
WiFiClient netClient;
PubSubClient mqtt(netClient);

unsigned long lastSample = 0;
unsigned long lastHeartbeat = 0;
unsigned long lastReconnect = 0;
uint32_t seqNo = 0;

char telemetryTopic[96];
char commandTopic[96];
char statusTopic[96];

void buildTopics() {
  snprintf(telemetryTopic, sizeof(telemetryTopic), "aiot/%s/%s/telemetry", MQTT_TENANT, DEVICE_ID);
  snprintf(commandTopic, sizeof(commandTopic), "aiot/%s/%s/cmd", MQTT_TENANT, DEVICE_ID);
  snprintf(statusTopic, sizeof(statusTopic), "aiot/%s/%s/status", MQTT_TENANT, DEVICE_ID);
}

void applyAction(const char *name, const char *value) {
  // Whitelist on the device too: never trust a single layer.
  if (strcmp(name, "led") == 0) {
    if (strcmp(value, "on") == 0) digitalWrite(LED_PIN, HIGH);
    else if (strcmp(value, "off") == 0) digitalWrite(LED_PIN, LOW);
  } else if (strcmp(name, "buzzer") == 0) {
    // Active buzzer assumed; for a passive buzzer use LEDC/PWM instead.
    if (strcmp(value, "beep") == 0) digitalWrite(BUZZER_PIN, HIGH);
    else if (strcmp(value, "silent") == 0) digitalWrite(BUZZER_PIN, LOW);
  }
}

void onMqttMessage(char *topic, byte *payload, unsigned int length) {
  JsonDocument doc;
  DeserializationError err = deserializeJson(doc, payload, length);
  if (err) {
    Serial.printf("[mqtt] bad json: %s\n", err.c_str());
    return;
  }
  const char *action = doc["action"] | "";
  const char *value = doc["value"] | "";
  Serial.printf("[mqtt] cmd action=%s value=%s\n", action, value);
  applyAction(action, value);
}

void ensureWifi() {
  if (WiFi.status() == WL_CONNECTED) return;
  static unsigned long lastTry = 0;
  if (millis() - lastTry < RECONNECT_MS) return;
  lastTry = millis();
  Serial.println("[wifi] reconnecting...");
  WiFi.disconnect();
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
}

void ensureMqtt() {
  if (mqtt.connected()) return;
  if (millis() - lastReconnect < RECONNECT_MS) return;
  lastReconnect = millis();
  String clientId = String("esp32-") + DEVICE_ID;
  Serial.println("[mqtt] connecting...");
  if (mqtt.connect(clientId.c_str(), MQTT_USER, MQTT_PASS, statusTopic, 1, true, "offline")) {
    mqtt.publish(statusTopic, "online", true);
    mqtt.subscribe(commandTopic, 1);
    Serial.printf("[mqtt] connected, subscribed %s\n", commandTopic);
  } else {
    Serial.printf("[mqtt] failed rc=%d\n", mqtt.state());
  }
}

void publishTelemetry(float temp, float hum) {
  JsonDocument doc;
  doc["ts"] = (uint32_t)(millis() / 1000);
  doc["seq"] = ++seqNo;
  doc["temp"] = serialized(String(temp, 1));
  doc["hum"] = serialized(String(hum, 1));
  doc["rssi"] = WiFi.RSSI();
  doc["fw"] = "1.0.0";
  char buffer[256];
  size_t n = serializeJson(doc, buffer, sizeof(buffer));
  mqtt.publish(telemetryTopic, buffer, n);
}

void setup() {
  Serial.begin(115200);
  pinMode(LED_PIN, OUTPUT);
  pinMode(BUZZER_PIN, OUTPUT);
  digitalWrite(LED_PIN, LOW);
  dht.begin();
  buildTopics();

  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setCallback(onMqttMessage);
  mqtt.setBufferSize(512);
  mqtt.setKeepAlive(30);
}

void loop() {
  ensureWifi();
  ensureMqtt();
  mqtt.loop();

  if (millis() - lastSample > SAMPLE_MS) {
    lastSample = millis();
    float temp = dht.readTemperature();
    float hum = dht.readHumidity();
    if (!isnan(temp) && !isnan(hum) && mqtt.connected()) {
      publishTelemetry(temp, hum);
      Serial.printf("[dht] temp=%.1f hum=%.1f\n", temp, hum);
    } else if (isnan(temp) || isnan(hum)) {
      Serial.println("[dht] read failed, skipped");
    }
  }

  if (millis() - lastHeartbeat > HEARTBEAT_MS && mqtt.connected()) {
    lastHeartbeat = millis();
    mqtt.publish(statusTopic, "online", true);
  }

  // Production: enable TLS (port 8883), signed OTA, and a hardware watchdog.
  delay(20);
}
