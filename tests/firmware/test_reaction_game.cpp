#include "ReactionGame.h"
#include <cassert>

using A = ReactionGame::Action;
using P = ReactionGame::Phase;

static void start(ReactionGame &game, uint32_t now) {
    assert(game.step(now, true, 0) == A::Boop);
    assert(game.step(now + 2499, true, 0) == A::None);
    assert(game.step(now + 2500, true, 0) == A::Draw);
    assert(game.phase() == P::Release);
    assert(game.step(now + 2600, false, 1500) == A::Draw);
    assert(game.phase() == P::Wait);
}

int main() {
    ReactionGame game;
    assert(game.step(0, true, 0) == A::Boop);
    assert(game.step(30, false, 0) == A::ReportTouch);
    assert(!game.active());
    start(game, 100);
    assert(game.step(4199, false, 0) == A::None);
    assert(game.step(4200, false, 0) == A::Draw && game.phase() == P::Go);
    game.cueDrawn(4250);
    assert(game.step(4500, true, 0) == A::Draw && game.phase() == P::Score);
    assert(game.score() == 250);
    assert(game.step(6700, true, 0) == A::Restore);
    assert(game.step(8000, false, 0) == A::None);
    start(game, 9000);
    assert(game.step(12000, true, 0) == A::Draw && game.phase() == P::Early);
    assert(game.step(15000, false, 0) == A::Restore);
    start(game, UINT32_MAX - 999);
    assert(game.step(3100, false, 0) == A::Draw && game.phase() == P::Go);
    assert(game.step(7100, false, 0) == A::Draw && game.phase() == P::Timeout);
    assert(game.step(9300, false, 0) == A::Restore);
    assert(game.step(9500, true, 0) == A::Boop);
    assert(game.step(12000, true, 0) == A::Draw);
    assert(game.step(20000, true, 0) == A::Restore);
    assert(game.step(20100, false, 0) == A::None);
}
