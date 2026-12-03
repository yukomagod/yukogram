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

// The window of the Yukogram brain with all of its own interface (chats and
// their modes, tones, the protection against scammers and viruses, the
// account protection, settings...), inside the client. Opens in the browser
// when the system has no WebView. Does nothing but tell why when the brain is
// not running.
void ShowBrainWindow(not_null<Window::SessionController*> controller);

} // namespace Yukogram
