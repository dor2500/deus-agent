// The connection to the app. Every call is answered by number, and events arrive between the answers.

const waiting = new Map();
let last = 0;
let onEvent = () => {};

window.deusBridge.onmessage = ({ data }) => {
  const message = JSON.parse(data);
  if (message.event) return onEvent(message.event);
  waiting.get(message.id)?.(message.value);
  waiting.delete(message.id);
};

export const listenTo = (handler) => { onEvent = handler; };

/** api.name(...arguments) runs in MainActivity.receive. */
export const api = new Proxy({}, {
  get: (_, name) => (...given) => new Promise((resolve) => {
    waiting.set(++last, resolve);
    window.deusBridge.postMessage(JSON.stringify({ id: last, name, arguments: given }));
  }),
});
