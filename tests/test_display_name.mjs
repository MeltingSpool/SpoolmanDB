import assert from "node:assert";

import dname from "../public/display-name.js";
const {
    getDisplayName,
    getSpoolValue,
    buildFilamentSearchText,
} = dname;

function test(name, fn) {
    try {
        fn();
        console.log("ok " + name);
    } catch (error) {
        console.error("not ok " + name);
        throw error;
    }
}

test("getDisplayName prefixes material when missing from raw name", function () {
    assert.strictEqual(
        getDisplayName({ name: "Plus BLACK", material: "ABS" }),
        "ABS • Plus BLACK"
    );
});

test("getDisplayName does not treat ePLA as standalone PLA", function () {
    assert.strictEqual(
        getDisplayName({ name: "ePLA Matte BLACK", material: "PLA" }),
        "PLA • ePLA Matte BLACK"
    );
});

test("buildFilamentSearchText makes refill products searchable", function () {
    const searchText = buildFilamentSearchText({
        manufacturer: "Example",
        name: "Black",
        material: "PLA",
        spool_type: "refill",
    });

    assert.ok(searchText.includes("refill"));
    assert.ok(!buildFilamentSearchText({ name: "Black" }).includes("none"));
});

test("buildFilamentSearchText includes composite display names", function () {
    const item = {
        id: "azurefilm_abs_plusblack_1000_175_p",
        manufacturer: "AzureFilm",
        name: "Plus BLACK",
        material: "ABS",
        color_hex: "000000",
    };
    const searchText = buildFilamentSearchText(item);

    assert.ok(searchText.includes("plus black"));
    assert.ok(searchText.includes("abs plus black"));
    assert.ok(searchText.includes("abs"));
});

test("buildFilamentSearchText keeps names that already include material", function () {
    const item = {
        manufacturer: "Example",
        name: "ABS Prime White",
        material: "ABS",
    };
    const searchText = buildFilamentSearchText(item);

    assert.ok(searchText.includes("abs prime white"));
    assert.strictEqual((searchText.match(/abs prime white/g) || []).length, 2);
});

test("buildFilamentSearchText does not treat ePLA as standalone PLA", function () {
    const item = {
        manufacturer: "Example",
        name: "ePLA Matte BLACK",
        material: "PLA",
    };
    const searchText = buildFilamentSearchText(item);

    assert.ok(searchText.includes("epla matte black"));
    assert.ok(searchText.includes("pla epla matte black"));
});

console.log("display-name tests passed");

// Keep frontend regression coverage in the existing CI entry point.
require("./test_schema_viewer.cjs")().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
