// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#pragma once

#include "base/basic_types.h"

namespace Window {
class SessionController;
} // namespace Window

namespace Yukogram {

// How Claude is reached and how much of the limits is used: the plan, the
// windows (5 hours, the week, ...) with the time of the reset, the daily
// calls of the brain. Buttons: check the limits now, check the connection,
// sign in to Claude, install Claude Code.
void ShowClaudeBox(not_null<Window::SessionController*> controller);

} // namespace Yukogram
