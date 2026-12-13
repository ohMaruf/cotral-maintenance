import { WebSocketServer } from "ws";
import { writeFileSync } from "node:fs";

const out = process.argv[2];
if (!out) {
  console.error("usage: node scripts/fake-server.mjs <output.png>");
  process.exit(2);
}

const request = {
  type: "capture",
  id: "fake-1",
  pano_id: "Q6DEybtcDq4KdS2CYAn0vA",
  heading: 344.87,
  pitch: 1.97,
  vfov: 15,
  viewport: { width: 1200, height: 800 },
};

const server = new WebSocketServer({ host: "127.0.0.1", port: 8765 });
console.log("listening on ws://127.0.0.1:8765, load the extension now");

server.on("connection", (socket) => {
  socket.on("message", (data) => {
    const message = JSON.parse(data.toString());
    if (message.type === "hello") {
      console.log("hello", message);
      socket.send(JSON.stringify(request));
      console.log("sent capture request");
    } else if (message.type === "captured") {
      writeFileSync(out, Buffer.from(message.png_base64, "base64"));
      const { png_base64, ...rest } = message;
      console.log(JSON.stringify(rest, null, 2));
      console.log("wrote", out);
      process.exit(0);
    } else if (message.type === "error") {
      console.error("error", message);
      process.exit(1);
    }
  });
});
