// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#pragma once

namespace Yukogram {

// Starts the brain (app/main.py) hidden next to the client, unless one is
// already answering on the saved address. Does nothing when the brain is
// switched off in the settings or not found. The brain that was started
// here is closed by StopBrain(); one that was running before is left alone.
void StartBrain();
void StopBrain();

} // namespace Yukogram
