-- emoji is the ID of a custom emoji (its name can change), or the unicode emoji itself.
CREATE TABLE reaction_roles (
  message_id INTEGER NOT NULL,
  emoji TEXT NOT NULL,
  role_id INTEGER NOT NULL,
  PRIMARY KEY (message_id, emoji)
);
