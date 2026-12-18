#pragma once
#include <stdint.h>

// Touch edges only. No calibrated coordinates, sleeps or storage writes.
class ReactionGame {
public:
    enum class Phase { Idle, Release, Wait, Go, Score, Early, Timeout };
    enum class Action { None, Boop, ReportTouch, Draw, Restore };

    bool active() const { return phase_ != Phase::Idle; }
    Phase phase() const { return phase_; }
    uint32_t score() const { return score_; }

    // Start measuring only once the cue is visible.
    void cueDrawn(uint32_t now) {
        if (phase_ == Phase::Go) since_ = now;
    }

    Action step(uint32_t now, bool down, uint32_t waitMs) {
        const bool press = down && !wasDown_;
        const bool release = !down && wasDown_;
        wasDown_ = down;
        const uint32_t elapsed = now - since_; // millis() can wrap
        switch (phase_) {
        case Phase::Idle:
            if (press) {
                holding_ = true;
                since_ = now;
                return Action::Boop;
            }
            if (holding_ && release) {
                holding_ = false;
                return Action::ReportTouch;
            }
            if (holding_ && elapsed >= 2500) {
                holding_ = false;
                return change(Phase::Release, now);
            }
            break;
        case Phase::Release:
            if (!down) {
                delay_ = waitMs;
                return change(Phase::Wait, now);
            }
            if (elapsed >= 8000) return change(Phase::Idle, now);
            break;
        case Phase::Wait:
            if (press) return change(Phase::Early, now);
            if (elapsed >= delay_) return change(Phase::Go, now);
            break;
        case Phase::Go:
            if (elapsed >= 4000) return change(Phase::Timeout, now);
            if (press) {
                score_ = elapsed;
                return change(Phase::Score, now);
            }
            break;
        default:
            if (elapsed >= 2200) return change(Phase::Idle, now);
        }
        return Action::None;
    }

private:
    Phase phase_ = Phase::Idle;
    bool wasDown_ = false;
    bool holding_ = false;
    uint32_t since_ = 0, delay_ = 0, score_ = 0;

    Action change(Phase phase, uint32_t now) {
        phase_ = phase;
        since_ = now;
        return active() ? Action::Draw : Action::Restore;
    }
};
