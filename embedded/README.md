# ESP32 and Wokwi

1. Copy include/secrets.example.h to include/secrets.h. Enter your Mosquitto username and password. The physical ESP32 also needs your Wi-Fi settings and the broker's LAN address.
2. Start Mosquitto and open the embedded folder with PlatformIO and Wokwi for VS Code.
3. Build the esp32dev_wokwi environment, then select **Wokwi: Start Simulator**. The simulator uses Wokwi-GUEST and host.wokwi.internal.
4. Check the ESP32 serial monitor for Wi-Fi, MQTT, temperature, humidity, and motion. Run the voice application from the repository root to test voice commands.

Once Wokwi connects to MQTT, HomeSync should show the light and fan as **Off**
and the door as **Closed** if the servo initialized. No command is needed.
Mosquitto retains the latest reported device states so the backend can also
sync if it starts after Wokwi.

Use esp32dev for the physical board. The fan indicator, door servo, and sensors run in esp32dev_wokwi.
