/**
 * In-memory history of the current chat.
 *
 * The server is stateless: this object is the only place where the
 * conversation lives, so a reload starts a new chat. Kept small and
 * independent from the DOM so later stages can reuse it.
 */
class Conversation {
  constructor() {
    this.messages = [];
    this.version = 0;
  }

  get length() {
    return this.messages.length;
  }

  addUser(content) {
    return this.#append("user", content);
  }

  addAssistant(content) {
    return this.#append("assistant", content);
  }

  remove(message) {
    const index = this.messages.indexOf(message);
    if (index !== -1) {
      this.messages.splice(index, 1);
    }
  }

  clear() {
    this.messages = [];
    // Bumped so in-flight requests can tell the chat was reset.
    this.version += 1;
  }

  /**
   * Messages to send with the next request: the most recent `limit` ones,
   * never starting with an assistant message.
   */
  context(limit) {
    const messages = this.messages.slice(-limit);
    while (messages.length > 0 && messages[0].role !== "user") {
      messages.shift();
    }
    return { messages, trimmed: messages.length < this.messages.length };
  }

  #append(role, content) {
    const message = { role, content };
    this.messages.push(message);
    return message;
  }
}