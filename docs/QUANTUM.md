# The quantum layer

A quantum circuit that learns, on four qubits, simulated exactly. Run it with `python3 ci/quantum.py`.

## What it does

Two numbers go in as rotation angles, two qubits each. Three layers of trainable RY turns follow, each closed by a ring of CNOT gates that entangle the qubits. The four qubits are measured, and a weighted sum of the four gives the answer. Slopes come from the parameter-shift rule: the circuit run a quarter turn either way.

Beside it run the same circuit with the entangling gates taken out, and a small classical network with as many weights, 17. Each learns from 200 points and is scored on 500 it never saw, over five seeds.

## What came out

| Task | Entangled | Without CNOTs | Classical, 17 weights |
|---|---|---|---|
| Same sign or not, which hangs on both numbers together | 97.1% | 51.7% | 92.7% |
| Inside a circle, where each number adds its own part | 97.3% | 96.1% | 86.0% |

The classical network got a fairer chance afterwards: at its best of three settings it reached 95.8% and 92.3%, and with 33 weights 96.2% and 95.7%.

So the entangling gates are what let the circuit learn an answer that needs both numbers, and it makes no difference where the numbers only add up.

## What it does not show

No quantum advantage. Four qubits are sixteen numbers, which any computer works out exactly; no quantum machine was used, and there is no noise. The two tasks are made up and small. The classical network was not searched for its best form.

## What is proved, and what is not

`quantum/Circuit.antt` is checked by AnTT, the proof checker of [Rattle](https://github.com/anthropics/rattle): a layer of entangling gates can be undone from both sides, so it only moves the sixteen amplitudes around.

`quantum/circuit.rt` is written for Rattle, in its Rust dialect. Rattle's compiler runs only on x86-64 Linux, and the file hasn't been through it yet, so the code itself is tested and not proved. Here rustc builds it. `.github/workflows/rattle.yml` is being used to build the compiler.
