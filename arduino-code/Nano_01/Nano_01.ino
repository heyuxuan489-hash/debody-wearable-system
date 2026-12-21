#include <a20260819-__inferencing.h>

#include <Arduino_BMI270_BMM150.h>
#include <Arduino_LPS22HB.h>
#include <Arduino_HS300x.h>
#include <Arduino_APDS9960.h>
#include <ArduinoBLE.h>


// ============================================================
// VIBRATION
// ============================================================

#define VIB_PIN 3


// ============================================================
// BLE
// ============================================================

BLEService motionService(
  "19b10000-e8f2-537e-4f6c-d104768a1214"
);


// Sense -> Python
BLEStringCharacteristic predictionCharacteristic(
  "19b10001-e8f2-537e-4f6c-d104768a1214",
  BLERead | BLENotify,
  64
);


// Python -> Sense
BLEStringCharacteristic commandCharacteristic(
  "19b10002-e8f2-537e-4f6c-d104768a1214",
  BLERead | BLEWrite,
  32
);


// ============================================================
// EDGE IMPULSE SENSOR SETUP
// ============================================================

enum sensor_status {
  NOT_USED = -1,
  NOT_INIT,
  INIT,
  SAMPLED
};


typedef struct {
  const char *name;
  float *value;
  uint8_t (*poll_sensor)(void);
  bool (*init_sensor)(void);
  sensor_status status;
} eiSensors;


#define CONVERT_G_TO_MS2 9.80665f
#define MAX_ACCEPTED_RANGE 2.0f
#define N_SENSORS 18


float ei_get_sign(float number);

bool init_IMU(void);
bool init_HTS(void);
bool init_BARO(void);
bool init_APDS(void);

uint8_t poll_acc(void);
uint8_t poll_gyr(void);
uint8_t poll_mag(void);
uint8_t poll_HTS(void);
uint8_t poll_BARO(void);
uint8_t poll_APDS_color(void);
uint8_t poll_APDS_proximity(void);
uint8_t poll_APDS_gesture(void);


static const bool debug_nn = false;

static float data[N_SENSORS];

static int8_t fusion_sensors[N_SENSORS];
static int fusion_ix = 0;


eiSensors sensors[] = {

  {"accX", &data[0], &poll_acc, &init_IMU, NOT_USED},
  {"accY", &data[1], &poll_acc, &init_IMU, NOT_USED},
  {"accZ", &data[2], &poll_acc, &init_IMU, NOT_USED},

  {"gyrX", &data[3], &poll_gyr, &init_IMU, NOT_USED},
  {"gyrY", &data[4], &poll_gyr, &init_IMU, NOT_USED},
  {"gyrZ", &data[5], &poll_gyr, &init_IMU, NOT_USED},

  {"magX", &data[6], &poll_mag, &init_IMU, NOT_USED},
  {"magY", &data[7], &poll_mag, &init_IMU, NOT_USED},
  {"magZ", &data[8], &poll_mag, &init_IMU, NOT_USED},

  {"temperature", &data[9], &poll_HTS, &init_HTS, NOT_USED},
  {"humidity", &data[10], &poll_HTS, &init_HTS, NOT_USED},

  {"pressure", &data[11], &poll_BARO, &init_BARO, NOT_USED},

  {"red", &data[12], &poll_APDS_color, &init_APDS, NOT_USED},
  {"green", &data[13], &poll_APDS_color, &init_APDS, NOT_USED},
  {"blue", &data[14], &poll_APDS_color, &init_APDS, NOT_USED},
  {"brightness", &data[15], &poll_APDS_color, &init_APDS, NOT_USED},

  {"proximity", &data[16], &poll_APDS_proximity, &init_APDS, NOT_USED},
  {"gesture", &data[17], &poll_APDS_gesture, &init_APDS, NOT_USED}
};


// ============================================================
// FIND SENSOR AXIS
// ============================================================

static int8_t ei_find_axis(char *axis_name) {

  for (int ix = 0; ix < N_SENSORS; ix++) {

    if (strstr(axis_name, sensors[ix].name)) {

      return ix;
    }
  }

  return -1;
}


// ============================================================
// CONNECT MODEL SENSOR LIST
// ============================================================

static bool ei_connect_fusion_list(
  const char *input_list
) {

  bool is_fusion = false;

  char *input_string =
    (char *)ei_malloc(
      strlen(input_list) + 1
    );


  if (input_string == NULL) {

    return false;
  }


  memset(
    input_string,
    0,
    strlen(input_list) + 1
  );


  strncpy(
    input_string,
    input_list,
    strlen(input_list)
  );


  memset(
    fusion_sensors,
    0,
    N_SENSORS
  );


  fusion_ix = 0;


  char *buff =
    strtok(
      input_string,
      "+"
    );


  while (buff != NULL) {

    int8_t found_axis =
      ei_find_axis(buff);


    is_fusion = false;


    if (found_axis >= 0) {

      if (fusion_ix < N_SENSORS) {

        fusion_sensors[
          fusion_ix++
        ] = found_axis;


        sensors[
          found_axis
        ].status = NOT_INIT;
      }


      is_fusion = true;
    }


    buff =
      strtok(
        NULL,
        "+ "
      );
  }


  ei_free(
    input_string
  );


  return is_fusion;
}


// ============================================================
// VIBRATION
// ============================================================

void vibrationShort() {

  digitalWrite(
    VIB_PIN,
    HIGH
  );

  delay(500);

  digitalWrite(
    VIB_PIN,
    LOW
  );
}


void vibrationSuccess() {

  for (
    int i = 0;
    i < 3;
    i++
  ) {

    digitalWrite(
      VIB_PIN,
      HIGH
    );

    delay(500);


    digitalWrite(
      VIB_PIN,
      LOW
    );


    if (i < 2) {

      delay(200);
    }
  }
}


// ============================================================
// CHECK BLE COMMAND
// ============================================================

void checkBLECommand() {

  if (
    commandCharacteristic.written()
  ) {

    String command =
      commandCharacteristic.value();


    command.trim();


    if (
      command == "VIB_SHORT"
    ) {

      vibrationShort();
    }


    else if (
      command == "VIB_SUCCESS"
    ) {

      vibrationSuccess();
    }
  }
}


// ============================================================
// SETUP
// ============================================================

void setup() {

  Serial.begin(115200);


  // ----------------------------------------------------------
  // vibration
  // ----------------------------------------------------------

  pinMode(
    VIB_PIN,
    OUTPUT
  );

  digitalWrite(
    VIB_PIN,
    LOW
  );


  // ----------------------------------------------------------
  // Edge Impulse sensors
  // ----------------------------------------------------------

  if (
    ei_connect_fusion_list(
      EI_CLASSIFIER_FUSION_AXES_STRING
    ) == false
  ) {

    Serial.println(
      "ERROR,sensor_list"
    );

    while (1);
  }


  for (
    int i = 0;
    i < fusion_ix;
    i++
  ) {

    if (
      sensors[
        fusion_sensors[i]
      ].status == NOT_INIT
    ) {

      sensors[
        fusion_sensors[i]
      ].status =
        (sensor_status)
        sensors[
          fusion_sensors[i]
        ].init_sensor();


      if (
        !sensors[
          fusion_sensors[i]
        ].status
      ) {

        Serial.print(
          "ERROR,sensor_init,"
        );

        Serial.println(
          sensors[
            fusion_sensors[i]
          ].name
        );
      }
    }
  }


  // ----------------------------------------------------------
  // BLE
  // ----------------------------------------------------------

  if (!BLE.begin()) {

    Serial.println(
      "BLE FAILED"
    );

    while (1);
  }


  BLE.setLocalName(
    "MotionSense_01"
  );


  BLE.setAdvertisedService(
    motionService
  );


  motionService.addCharacteristic(
    predictionCharacteristic
  );


  motionService.addCharacteristic(
    commandCharacteristic
  );


  BLE.addService(
    motionService
  );


  predictionCharacteristic.writeValue(
    "READY"
  );


  commandCharacteristic.writeValue(
    ""
  );


  BLE.advertise();


  Serial.println(
    "BLE READY: MotionSense_01"
  );
}


// ============================================================
// LOOP
// ============================================================

void loop() {

  BLE.poll();


  checkBLECommand();


  // ==========================================================
  // CHECK MODEL SENSOR COUNT
  // ==========================================================

  if (
    EI_CLASSIFIER_RAW_SAMPLES_PER_FRAME
    != fusion_ix
  ) {

    Serial.println(
      "ERROR,sensor_mismatch"
    );

    delay(500);

    return;
  }


  // ==========================================================
  // INPUT BUFFER
  // ==========================================================

  float buffer[
    EI_CLASSIFIER_DSP_INPUT_FRAME_SIZE
  ] = {0};


  // ==========================================================
  // SAMPLE
  // ==========================================================

  for (
    size_t ix = 0;
    ix < EI_CLASSIFIER_DSP_INPUT_FRAME_SIZE;
    ix += EI_CLASSIFIER_RAW_SAMPLES_PER_FRAME
  ) {

    BLE.poll();


    int64_t next_tick =
      (int64_t)micros()
      +
      (
        (int64_t)
        EI_CLASSIFIER_INTERVAL_MS
        *
        1000
      );


    for (
      int i = 0;
      i < fusion_ix;
      i++
    ) {

      int sensorIndex =
        fusion_sensors[i];


      if (
        sensors[
          sensorIndex
        ].status == INIT
      ) {

        sensors[
          sensorIndex
        ].poll_sensor();


        sensors[
          sensorIndex
        ].status = SAMPLED;
      }


      if (
        sensors[
          sensorIndex
        ].status == SAMPLED
      ) {

        buffer[
          ix + i
        ] =
          *sensors[
            sensorIndex
          ].value;


        sensors[
          sensorIndex
        ].status = INIT;
      }
    }


    int64_t wait_time =
      next_tick
      -
      (int64_t)micros();


    if (
      wait_time > 0
    ) {

      delayMicroseconds(
        wait_time
      );
    }
  }


  // ==========================================================
  // SIGNAL
  // ==========================================================

  signal_t signal;


  int err =
    numpy::signal_from_buffer(
      buffer,
      EI_CLASSIFIER_DSP_INPUT_FRAME_SIZE,
      &signal
    );


  if (
    err != 0
  ) {

    return;
  }


  // ==========================================================
  // CLASSIFIER
  // ==========================================================

  ei_impulse_result_t result = {0};


  err =
    run_classifier(
      &signal,
      &result,
      debug_nn
    );


  if (
    err != EI_IMPULSE_OK
  ) {

    return;
  }


  // ==========================================================
  // FIND BEST LABEL
  // ==========================================================

  float bestScore = 0.0;

  const char *bestLabel =
    "unknown";


  for (
    size_t ix = 0;
    ix < EI_CLASSIFIER_LABEL_COUNT;
    ix++
  ) {

    float score =
      result
      .classification[ix]
      .value;


    if (
      score > bestScore
    ) {

      bestScore =
        score;


      bestLabel =
        result
        .classification[ix]
        .label;
    }
  }


  // ==========================================================
  // SEND OVER BLE
  //
  // RESULT,kaihetiao,0.893
  // ==========================================================

  String message =
    "RESULT,";


  message +=
    bestLabel;


  message +=
    ",";


  message +=
    String(
      bestScore,
      3
    );


  predictionCharacteristic.writeValue(
    message
  );


  // debugging over USB
  Serial.println(
    message
  );


  BLE.poll();

  checkBLECommand();
}


// ============================================================
// SENSOR FUNCTIONS
// ============================================================

float ei_get_sign(
  float number
) {

  return (
    number >= 0.0
  )
  ?
  1.0
  :
  -1.0;
}


bool init_IMU(void) {

  static bool init_status =
    false;


  if (!init_status) {

    init_status =
      IMU.begin();
  }


  return init_status;
}


bool init_HTS(void) {

  static bool init_status =
    false;


  if (!init_status) {

    init_status =
      HS300x.begin();
  }


  return init_status;
}


bool init_BARO(void) {

  static bool init_status =
    false;


  if (!init_status) {

    init_status =
      BARO.begin();
  }


  return init_status;
}


bool init_APDS(void) {

  static bool init_status =
    false;


  if (!init_status) {

    init_status =
      APDS.begin();
  }


  return init_status;
}


uint8_t poll_acc(void) {

  if (
    IMU.accelerationAvailable()
  ) {

    IMU.readAcceleration(
      data[0],
      data[1],
      data[2]
    );


    for (
      int i = 0;
      i < 3;
      i++
    ) {

      if (
        fabs(data[i])
        >
        MAX_ACCEPTED_RANGE
      ) {

        data[i] =
          ei_get_sign(
            data[i]
          )
          *
          MAX_ACCEPTED_RANGE;
      }
    }


    data[0] *=
      CONVERT_G_TO_MS2;

    data[1] *=
      CONVERT_G_TO_MS2;

    data[2] *=
      CONVERT_G_TO_MS2;
  }


  return 0;
}


uint8_t poll_gyr(void) {

  if (
    IMU.gyroscopeAvailable()
  ) {

    IMU.readGyroscope(
      data[3],
      data[4],
      data[5]
    );
  }


  return 0;
}


uint8_t poll_mag(void) {

  if (
    IMU.magneticFieldAvailable()
  ) {

    IMU.readMagneticField(
      data[6],
      data[7],
      data[8]
    );
  }


  return 0;
}


uint8_t poll_HTS(void) {

  data[9] =
    HS300x.readTemperature();


  data[10] =
    HS300x.readHumidity();


  return 0;
}


uint8_t poll_BARO(void) {

  data[11] =
    BARO.readPressure();


  return 0;
}


uint8_t poll_APDS_color(void) {

  int temp_data[4];


  if (
    APDS.colorAvailable()
  ) {

    APDS.readColor(
      temp_data[0],
      temp_data[1],
      temp_data[2],
      temp_data[3]
    );


    data[12] =
      temp_data[0];

    data[13] =
      temp_data[1];

    data[14] =
      temp_data[2];

    data[15] =
      temp_data[3];
  }


  return 0;
}


uint8_t poll_APDS_proximity(void) {

  if (
    APDS.proximityAvailable()
  ) {

    data[16] =
      (float)
      APDS.readProximity();
  }


  return 0;
}


uint8_t poll_APDS_gesture(void) {

  if (
    APDS.gestureAvailable()
  ) {

    data[17] =
      (float)
      APDS.readGesture();
  }


  return 0;
}
