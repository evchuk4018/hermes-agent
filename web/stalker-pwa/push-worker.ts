// Live-only worker entry; not registered until a verified backend is ready
// and the actual browser owner has explicitly opted in.
import {installPushHandlers,type PushSurface} from '../src/stalker/live-push-handlers'
installPushHandlers(self as unknown as PushSurface)
