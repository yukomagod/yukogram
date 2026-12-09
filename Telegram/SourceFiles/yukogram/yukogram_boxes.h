// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#pragma once

#include "base/basic_types.h"
#include "data/data_peer_id.h"

#include <QtCore/QString>

namespace Window {
class SessionController;
} // namespace Window

namespace Yukogram {

// What was missed in the chat, in a few lines (the brain reads the last
// messages and the AI writes it).
void ShowSummaryBox(
	not_null<Window::SessionController*> controller,
	PeerId peerId,
	const QString &title);

// What Yukogram knows about the person in a private chat: the card (the
// character, what matters to them, what hurts, how they write). It can be
// changed by hand or written again by the AI.
void ShowCardBox(
	not_null<Window::SessionController*> controller,
	PeerId peerId,
	const QString &title);

// The same by the key the brain knows the person by (a chat id, or "src:..."
// for a person known only from a loaded export).
void ShowPersonBox(
	not_null<Window::SessionController*> controller,
	const QString &key,
	const QString &title);

// The promises and reminders the brain keeps: done, later, remove.
void ShowPromisesBox(not_null<Window::SessionController*> controller);

} // namespace Yukogram
