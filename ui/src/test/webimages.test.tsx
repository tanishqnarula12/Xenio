import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeAll, describe, expect, it, vi } from "vitest";
import type { WebImage } from "../api/types";
import { RichText } from "../components/RichText";
import { parseAsks, searchWords } from "../components/WebImages";
import { AppController } from "../state/controller";
import { AppProvider } from "../state/context";
import { Store } from "../state/store";
import { FakeApi } from "./fakes";

const pic = (id: string, title: string): WebImage => ({ id, title, source: `https://commons.wikimedia.org/wiki/File:${title}`, license: "CC0", author: "Someone", width: 960, height: 540 });

function show(api: FakeApi, text: string) {
  const store = new Store();
  const app = new AppController(api, store);
  return render(<AppProvider store={store} app={app}><RichText text={text} /></AppProvider>);
}

beforeAll(() => {
  URL.createObjectURL = vi.fn(() => "blob:picture");
  URL.revokeObjectURL = vi.fn();
});

describe("pictures from the web in an answer", () => {
  it("reads searches and captions, at most three, never an address", () => {
    expect(parseAsks("- AES round function | One full round\nDES Feistel function\n\n3. a\nb\nc")).toEqual([
      { query: "AES round function", caption: "One full round" }, { query: "DES Feistel function", caption: "" }, { query: "a", caption: "" }]);
  });

  it("shows what Commons found, with its credit and source, and opens larger", async () => {
    const api = new FakeApi();
    api.webImages.mockResolvedValue({ query: "AES round function", images: [pic("wi_1", "AES round"), pic("wi_2", "AES round 2"), pic("wi_3", "AES round 3")] });
    show(api, "Here it is:\n\n```images\nAES round function | One full round\n```\n\nAfter.");
    const pictures = await screen.findAllByRole("img", { name: "One full round" });
    expect(pictures).toHaveLength(2);  // one search: its best two
    expect(api.webImages).toHaveBeenCalledWith("AES round function", expect.anything());
    expect(api.webImageFile).toHaveBeenCalledWith("wi_1", expect.anything());
    const credit = screen.getByRole("link", { name: "AES round" });
    expect(credit).toHaveAttribute("href", "https://commons.wikimedia.org/wiki/File:AES%20round");
    expect(credit).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getAllByText(/Wikimedia Commons · CC0/)).toHaveLength(2);
    await waitFor(() => expect(screen.getAllByRole("link", { name: /^Source: AES round on Wikimedia Commons$/ })).toHaveLength(1));
    expect(screen.getAllByRole("link", { name: /^Source: / })[0]).toHaveAttribute("href", "https://commons.wikimedia.org/wiki/File:AES%20round");
    await userEvent.click(screen.getAllByRole("button", { name: /Show larger/ })[0]!);
    expect(screen.getByRole("dialog", { name: "The picture, larger" })).toBeInTheDocument();
  });

  it("nothing found shows nothing, and an unfinished block asks nothing yet", async () => {
    const api = new FakeApi();
    const { container, rerender } = show(api, "```images\nAES round function");
    expect(api.webImages).not.toHaveBeenCalled();
    expect(container.querySelector(".term")).toBeNull();  // never a code box for it
    rerender(<AppProvider store={new Store()} app={new AppController(api, new Store())}><RichText text={"```images\nzzz\n```"} /></AppProvider>);
    await waitFor(() => expect(api.webImages).toHaveBeenCalled());
    await waitFor(() => expect(container.querySelector(".webpics")).toBeNull());
    expect(screen.queryByRole("img")).toBeNull();
  });

  it("a file name written as a search becomes its words", () => {
    expect(searchWords("File:Jensen_Huang_NVIDIA_CEO.jpg")).toBe("Jensen Huang NVIDIA CEO");
    expect(parseAsks("Jensen_Huang.png | At a keynote")).toEqual([{ query: "Jensen Huang", caption: "At a keynote" }]);
  });

  it("a picture block wrapped in a text fence is shown as pictures, never as text", async () => {
    const api = new FakeApi();
    api.webImages.mockResolvedValue({ query: "Jensen Huang NVIDIA CEO", images: [pic("wi_9", "Jensen Huang.jpg")] });
    show(api, "Here he is.\n\n```text\nimages\nJensen_Huang_NVIDIA_CEO.jpg | Jensen Huang at a keynote\n```");
    await waitFor(() => expect(api.webImages).toHaveBeenCalledWith("Jensen Huang NVIDIA CEO", expect.anything()));
    expect(screen.queryByText(/Jensen_Huang_NVIDIA_CEO/)).toBeNull();
  });

  it("a picture found through Openverse credits its own site", async () => {
    const api = new FakeApi();
    api.webImages.mockResolvedValue({ query: "Jensen Huang", images: [{ ...pic("wi_8", "Jensen Huang at Computex"), source: "https://www.flickr.com/photos/x/1", license: "CC BY-SA 2.0", site: "Flickr via Openverse" }] });
    show(api, "```images\nJensen Huang\n```");
    expect(await screen.findByRole("link", { name: "Source: Jensen Huang at Computex on Flickr via Openverse" })).toHaveTextContent("flickr.com");
    expect(screen.getByText(/Flickr via Openverse · CC BY-SA 2.0/)).toBeInTheDocument();
  });
});
