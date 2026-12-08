"""Exercise six new file invitations through the owner and guest pages."""

from playwright.sync_api import expect

from .format_fixtures import NEW, OLD


def file_workflows(root, host, guest):
    cases = [
        ("session-A.pptx", "Revise a presentation or PDF"),
        ("session-A.pdf", "Revise a presentation or PDF"),
        ("review.docx", "Edit document text"),
        ("magazine.idml", "Edit document text"),
        ("facade.jpg", "Annotate or replace an image"),
        ("badge.png", "Annotate or replace an image"),
    ]
    for name, action in cases:
        source = root / name
        host.get_by_role("button", name="New invitation", exact=True).click()
        host.get_by_role("button", name=action).click()
        host.get_by_role("button", name=name, exact=True).click()
        scoped = source.suffix in (".docx", ".idml")
        if scoped:
            label = OLD if source.suffix == ".docx" else "Lorem ipsum"
            host.get_by_role("checkbox", name=label, exact=False).first.check()
        elif source.suffix in (".jpg", ".png"):
            host.get_by_label("Invite someone to").select_option("image.replace")
        host.get_by_role("button", name="Create invitation").click()
        host.get_by_role("button", name="Copy invitation link").click()
        expect(host.get_by_role("button", name="Copied", exact=True)).to_be_visible()
        guest.goto(host.evaluate("navigator.clipboard.readText()"))
        if scoped:
            guest.locator("#f0").fill(NEW)
        else:
            expect(guest.locator("#send")).to_be_disabled()
            original = guest.get_by_role("link", name="Download original", exact=False)
            with guest.expect_download() as downloading:
                original.click()
            assert downloading.value.path().read_bytes() == source.read_bytes()
            file = guest.locator('input[type="file"]')
            revised = root / ("new-" + name)
            if source.suffix == ".png":
                file.set_input_files(root / "new-facade.jpg")
                expect(guest.locator("#send")).to_be_disabled()
            file.set_input_files(revised)
        guest.locator("#name").fill("Guest " + name)
        expect(guest.locator("#save-state")).to_contain_text("saved", ignore_case=True)
        guest.reload()
        expect(guest.locator("#name")).to_have_value("Guest " + name)
        if scoped:
            expect(guest.locator("#f0")).to_have_value(NEW)
        else:
            assert (
                guest.locator('input[type="file"]').evaluate("(input) => input.files[0].name") == revised.name
            )
        assert guest.evaluate("document.documentElement.scrollWidth <= innerWidth")
        guest.screenshot(path=root.parent / (name + "-guest.png"), full_page=True)
        if source.suffix == ".jpg":
            # Plain HTTP LAN guests have random values but no secure-context digest API.
            guest.evaluate("Object.defineProperty(crypto, 'subtle', {value: undefined})")
        guest.get_by_role("button", name="Send contribution").click()
        expect(guest.get_by_text("Received by the owner. Awaiting review.", exact=True)).to_be_visible()
        host.get_by_role("button", name="Refresh contributions").click()
        contributor = host.get_by_role("checkbox", name="Guest " + name, exact=True)
        expect(contributor).to_be_visible()
        if not scoped:
            links = host.locator(".file-side a[href]")
            expect(links).to_have_count(2)
            with host.expect_download() as downloading:
                links.nth(1).click()
            assert downloading.value.path().read_bytes() == revised.read_bytes()
        host.screenshot(path=root.parent / (name + "-review.png"), full_page=True)
        contributor.check()
        host.get_by_role("button", name="Preview selected").click()
        host.get_by_role("button", name="Accept and return").click()
        expect(host.get_by_role("button", name="Open result")).to_be_visible()
        (returned,) = root.glob(source.stem + ".COAT-*" + source.suffix)
        if not scoped:
            assert returned.read_bytes() == revised.read_bytes()
