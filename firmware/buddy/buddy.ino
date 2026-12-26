
#include <Arduino.h>
#include <SPI.h>

#include <Adafruit_GFX.h>
#include <Adafruit_ILI9341.h>
#include <XPT2046_Touchscreen.h>

#include "HardwareConfig.h"
#include "SerialProtocol.h"
#include "Mood.h"
#include "CharacterRenderer.h"
#include "AnimationEngine.h"
#include "MoodStorage.h"
#include "PreferencesBackend.h"
#include "ArtworkPlayer.h"
#include "ReactionGame.h"


// --------------------------------------------------
// Hardware instances
// --------------------------------------------------

Adafruit_ILI9341 tft(
    Hardware::TFT_CS,
    Hardware::TFT_DC,
    Hardware::TFT_RST
);

XPT2046_Touchscreen touch(
    Hardware::TOUCH_CS
);

CharacterRenderer renderer(tft);

AnimationEngine animationEngine;

PreferencesBackend storageBackend;

MoodStorage moodStorage(storageBackend);


// --------------------------------------------------
// Configuration and application state
// --------------------------------------------------

constexpr uint32_t BOOP_DURATION_MS = 1000;

constexpr uint32_t LOOP_DELAY_MS = 5;

Mood activeMood = MoodModel::defaultMood();

AnimationFrame displayedFrame{};

ReactionGame game;

bool booping = false;

uint32_t boopStartedAt = 0;


// --------------------------------------------------
// Hardware initialization
// --------------------------------------------------

void initializeHardware() {

    Serial.setRxBufferSize(
        Hardware::SERIAL_RX_BUFFER_SIZE
    );

    Serial.begin(Hardware::SERIAL_BAUD);

    pinMode(Hardware::TFT_CS, OUTPUT);

    pinMode(Hardware::TOUCH_CS, OUTPUT);

    digitalWrite(Hardware::TFT_CS, HIGH);

    digitalWrite(Hardware::TOUCH_CS, HIGH);

    SPI.begin(
        Hardware::SPI_SCK,
        Hardware::SPI_MISO,
        Hardware::SPI_MOSI
    );

    tft.begin(
        Hardware::TFT_SPI_FREQUENCY
    );

    tft.setRotation(
        Hardware::DISPLAY_ROTATION
    );

    touch.begin(SPI);

    touch.setRotation(
        Hardware::TOUCH_ROTATION
    );
}


// --------------------------------------------------
// Mood management
// --------------------------------------------------

const Mood& getActiveMood() {

    return activeMood;
}


void showActiveMood() {
    if (game.active()) return;

    if (ArtworkPlayer::show()) {
        return;
    }

    displayedFrame = AnimationFrame{};

    renderer.render(
        activeMood,
        displayedFrame
    );

    animationEngine.reset(
        activeMood.animation,
        millis()
    );
}

void redrawArtworkIfIdle() {
    if (!booping) {
        showActiveMood();
    }
}


bool applyMood(const Mood& mood) {

    // Persist before modifying application state
    if (!moodStorage.save(mood)) {

        return false;
    }

    activeMood = mood;

    // Allow temporary reactions to finish
    if (!booping) {

        showActiveMood();
    }

    return true;
}



// --------------------------------------------------
// Animation management
// --------------------------------------------------

void updateAnimation() {

    // Give the reaction or game exclusive access to the display.
    if (booping || game.active()) {
        return;
    }

    if (ArtworkPlayer::active()) {
        ArtworkPlayer::tick();
        return;
    }

    AnimationFrame nextFrame =
        animationEngine.tick(millis());

    renderer.renderAnimation(
        activeMood,
        displayedFrame,
        nextFrame
    );

    displayedFrame = nextFrame;
}


// --------------------------------------------------
// Interaction handling
// --------------------------------------------------

void startBoop() {
    if (game.active()) return;

    booping = true;

    Mood reaction = MoodModel::boopMood(activeMood);

    // Display a fixed temporary reaction.
    if (!ArtworkPlayer::showBoop()) {
        renderer.render(
            reaction,
            AnimationFrame{}
        );
    }

    boopStartedAt = millis();
}


void drawGame() {
    using Phase = ReactionGame::Phase;
    const auto phase = game.phase();
    const bool go = phase == Phase::Go;
    tft.fillScreen(go ? 0x244B : 0x2127);
    tft.setTextColor(ILI9341_WHITE);
    tft.setTextSize(2);
    tft.setCursor(82, 28);
    tft.print("CATCH A HEART");
    const uint16_t color = go ? 0xFB12 : 0xC558;
    tft.fillCircle(143, 99, 21, color);
    tft.fillCircle(177, 99, 21, color);
    tft.fillTriangle(123, 108, 197, 108, 160, 150, color);
    tft.setCursor(40, 181);
    switch (phase) {
    case Phase::Release: tft.print("Lift your finger"); break;
    case Phase::Wait:    tft.print("Wait for green..."); break;
    case Phase::Go:      tft.setTextSize(3); tft.setCursor(90, 175); tft.print("TAP NOW!"); break;
    case Phase::Early:   tft.print("Too soon!"); break;
    case Phase::Timeout: tft.print("Time is up!"); break;
    case Phase::Score:   tft.print("Caught in "); tft.print(game.score()); tft.print(" ms"); break;
    default: break;
    }
    game.cueDrawn(millis());
}

void updateTouch() {
    using Action = ReactionGame::Action;
    const bool down = touch.touched();
    const uint32_t waitMs = game.phase() == ReactionGame::Phase::Release && !down
        ? random(1100, 3501) : 0;
    switch (game.step(millis(), down, waitMs)) {
    case Action::Boop:
        startBoop();
        break;
    case Action::ReportTouch:
        // A completed short press is a physical boop. Game taps stay local.
        SerialProtocol::emitBoopEvent();
        break;
    case Action::Draw:
        booping = false;
        drawGame();
        break;
    case Action::Restore:
        showActiveMood();
        break;
    default: break;
    }
}


void updateInteraction() {

    if (!booping) {
        return;
    }

    uint32_t elapsed =
        millis() - boopStartedAt;

    if (elapsed >= BOOP_DURATION_MS) {

        booping = false;

        showActiveMood();
    }
}


// --------------------------------------------------
// Protocol handlers
// --------------------------------------------------

const SerialProtocol::Handlers handlers = {

    startBoop,

    applyMood,

    getActiveMood
};


// --------------------------------------------------
// Arduino lifecycle
// --------------------------------------------------


void setup() {

    initializeHardware();

    // Open nonvolatile storage
    storageBackend.begin();

    // Restore the saved mood or use the default
    const auto restoreResult = moodStorage.restore(activeMood);

    ArtworkPlayer::begin(tft, redrawArtworkIfIdle);

    // Render the restored appearance
    showActiveMood();

    // Preserve the existing startup handshake
    SerialProtocol::emitReady();

    // Report the storage restoration outcome
    SerialProtocol::emitStorageStatus(
        MoodStorage::statusName(
            restoreResult
        )
    );
}



void loop() {

    SerialProtocol::poll(handlers);

    updateTouch();

    updateInteraction();

    updateAnimation();

    delay(LOOP_DELAY_MS);
}
