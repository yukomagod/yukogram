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

// The protection of the account: the devices that are signed in (this one,
// the ones the user marked as theirs, the strangers), the cloud password,
// the code of the last login. Strangers can be signed out, only on the
// user's command.
void ShowProtectBox(not_null<Window::SessionController*> controller);

// What Yukogram did and why: sent, suggested, skipped, mistakes.
void ShowJournalBox(not_null<Window::SessionController*> controller);

// The tones of an answer: the list, a new one, changing, removing.
void ShowTonesBox(not_null<Window::SessionController*> controller);

// The settings of the brain that are not secret: switches and numbers (how
// many variants, the daily limit of requests...). The keys of the AI stay
// with the brain.
void ShowBrainSettingsBox(not_null<Window::SessionController*> controller);

// What Yukogram did by itself today, where it called the user, who waits.
void ShowDigestBox(not_null<Window::SessionController*> controller);

// What the brain has checked among the files it was sent, with the verdicts.
void ShowFilesBox(not_null<Window::SessionController*> controller);

} // namespace Yukogram
