# Internet Topology Zoo

From [InternetTopologyZoo](https://github.com/mroughan/InternetTopologyZoo), commit
`51118849b99534f01010d885d66321433a7eef9e` (`graphml/`), under the Creative Commons Attribution
4.0 International licence: about 260 telecommunication networks (backbones of research and
commercial operators, at the level of points of presence). `convert.py` made `instances/`: each
network is undirected, reduced to its largest connected component, without self-loops, with its
parallel links as separate edges, and every edge up with probability 0.875 (a failure
probability of 0.125, as in Duenas-Osorio, Meel, Paredes and Vardi, "Counting-Based Reliability
Estimation for Power-Transmission Grids", AAAI 2017). If you use them, cite

```
@article{knightInternetTopologyZoo2011,
  title = {The {{Internet Topology Zoo}}},
  author = {Knight, Simon and Nguyen, Hung X. and Falkner, Nickolas and Bowden, Rhys and Roughan, Matthew},
  year = {2011},
  journal = {IEEE Journal on Selected Areas in Communications},
  volume = {29},
  number = {9},
  pages = {1765--1775}
}
```
