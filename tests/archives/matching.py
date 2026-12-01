"""What the archives' paper-match tests share: a paper as an archive lists it, and the text of one."""

TITLE = "Responses of pyramidal cell somata and apical dendrites in mouse visual cortex over multiple days"


def paper(doi, relation="IsDescribedBy", title=TITLE, preprint=False):
    return {"doi": doi, "title": title, "relation": relation, "preprint": preprint}


def text(body):
    return f"{TITLE}\nGillon, Lecoq et al.\n\n{body}"
