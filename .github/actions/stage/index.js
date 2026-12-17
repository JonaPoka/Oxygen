// Adapted from ungoogled-chromium-windows (BSD-3-Clause).
import * as core from '@actions/core';
import * as io from '@actions/io';
import * as exec from '@actions/exec';
import { DefaultArtifactClient } from '@actions/artifact';
import * as glob from '@actions/glob';

// scripts/build.py --ci exits with this when its time budget runs out.
const BUILD_TIMEOUT_EXIT_CODE = 124;
const ROOT = 'C:\\oxygen';
const BUILD_DIR = `${ROOT}\\build`;
const TREE_ARTIFACT = 'oxygen-build-tree';
const RELEASE_ARTIFACT = 'oxygen-windows-x64';

async function uploadWithRetries(artifact, name, files, rootDir) {
    for (let attempt = 0; attempt < 5; ++attempt) {
        try {
            await artifact.deleteArtifact(name);
        } catch (e) {
            // No artifact of that name yet.
        }
        try {
            await artifact.uploadArtifact(name, files, rootDir,
                {retentionDays: 7, compressionLevel: 0});
            return;
        } catch (e) {
            console.error(`Uploading ${name} failed: ${e}`);
            await new Promise(r => setTimeout(r, 10000));
        }
    }
    throw new Error(`Could not upload ${name}`);
}

async function run() {
    // Ninja is stopped with Ctrl+Break; don't let it end this action.
    process.on('SIGINT', () => {});

    const finished = core.getBooleanInput('finished', {required: true});
    const fromArtifact = core.getBooleanInput('from_artifact', {required: true});
    console.log(`finished: ${finished}, from_artifact: ${fromArtifact}`);
    if (finished) {
        core.setOutput('finished', true);
        return;
    }

    const artifact = new DefaultArtifactClient();
    if (fromArtifact) {
        await exec.exec(process.execPath,
            [`${import.meta.dirname}\\download.js`, TREE_ARTIFACT, BUILD_DIR]);
        await exec.exec('7z', ['x', `${BUILD_DIR}\\artifacts.zip`, `-o${BUILD_DIR}`, '-y']);
        await io.rmRF(`${BUILD_DIR}\\artifacts.zip`);
    }

    await exec.exec('python', ['-m', 'pip', 'install', '-r', 'requirements.txt'], {cwd: ROOT});
    const retCode = await exec.exec('python',
        ['scripts\\build.py', '--ci', '--tarball', '--low-disk', '-j', '2'],
        {cwd: ROOT, ignoreReturnCode: true});

    if (retCode === 0) {
        core.setOutput('finished', true);
        const globber = await glob.create(
            `${BUILD_DIR}\\oxygen_*_installer_*.exe\n${BUILD_DIR}\\oxygen_*_windows_*.zip`,
            {matchDirectories: false});
        await uploadWithRetries(artifact, RELEASE_ARTIFACT, await globber.glob(), BUILD_DIR);
    } else if (retCode === BUILD_TIMEOUT_EXIT_CODE) {
        // Give Ninja's file handles a moment to close before archiving.
        await new Promise(r => setTimeout(r, 5000));
        await exec.exec('7z', ['a', '-tzip', `${ROOT}\\artifacts.zip`, `${BUILD_DIR}\\src`,
            '-mx=3', '-mtc=on'], {ignoreReturnCode: true});
        await uploadWithRetries(artifact, TREE_ARTIFACT, [`${ROOT}\\artifacts.zip`], ROOT);
        core.setOutput('finished', false);
    } else {
        throw new Error(`Build failed with exit code ${retCode}`);
    }
}

run().catch(err => core.setFailed(err.message));
