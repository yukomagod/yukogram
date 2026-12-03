// This is the source code of Yukogram Desktop, a fork of AyuGram Desktop,
// which is a fork of Telegram Desktop.
//
// It is distributed under the GNU GPL v3 with the same terms as the code
// it is based on, see LICENSE and LEGAL in the repository root.
#pragma once

#include "rpl/producer.h"

#include <QtCore/QString>

namespace Yukogram {

// Starts listening to the events of the brain, once. The alerts of the brain
// (a scammer, a dangerous file, a login to the account from somewhere else...)
// appear as messages in the window of the client.
void StartEvents();

// Fires with the brain's id of a chat when the variants the brain has
// prepared for it appeared or went away.
[[nodiscard]] rpl::producer<QString> ReadyChanges();

} // namespace Yukogram
